"""Pure big-endian decoder and bounded, identity-fenced read adapter.

No writes, hooks, persistent polling, or dependencies on the research database.
The pure decoder can consume existing bulk fighter blocks when available.
"""
from dataclasses import dataclass, asdict
import math
import struct
from . import fields as F
from tvcgui.core.constants import SLOTS, CHAR_NAMES, BAD_PTRS, INDIR_PROBES

SLOT_ADDR = {name: address for name, address, _ in SLOTS}
SLOT_INDEX = {'P1-C1': 0, 'P2-C1': 1, 'P1-C2': 2, 'P2-C2': 3}
DIRECTOR = 0x803EFB4C

class SnapshotError(ValueError):
    pass


def u(b, off=0): return struct.unpack_from('>I', b, off)[0]
def s(b, off=0): return struct.unpack_from('>i', b, off)[0]
def f(b, off=0):
    v = struct.unpack_from('>f', b, off)[0]
    if not math.isfinite(v):
        raise SnapshotError('Non-finite clock or ledger value')
    return v


def valid_range(a, n):
    return isinstance(a, int) and a % 4 == 0 and n > 0 and (
        0x80000000 <= a <= 0x81800000-n or 0x90000000 <= a <= 0x94000000-n)

@dataclass(frozen=True)
class LedgerEntry:
    index: int
    kind: int
    key: int
    count: int
    elapsed: float

@dataclass(frozen=True)
class Collision:
    flags: int
    delay: float
    duration: float
    repeat_limit: int
    aggregate_limit: int
    repeat_interval: float
    property_a_raw: int
    property_b_raw: int
    authored_damage_raw: int
    registrations: int
    geometry_type: int
    shape_pointer: int
    companion_pointer: int
    delta_pointer: int
    capacity: int
    ledger: tuple[LedgerEntry, ...]

    @property
    def phase(self):
        # Preserve raw flags separately; not an assertion of shape eligibility.
        if self.flags & 2: return 'Inhibited (mask 0x2)'
        if self.flags & 1: return 'Active flag set'
        if math.isclose(self.duration, -0.1, abs_tol=1e-7): return 'Expired marker'
        if self.duration == -1: return 'Update skipped (-1 duration)'
        if self.delay >= 0: return 'Pending countdown'
        return 'Inactive / other'

    def repeat_gate(self, entry):
        if entry.kind != 0 or entry.key == -1: return 'Not evaluated'
        if self.repeat_interval < 0: return 'Blocked: negative interval'
        if self.repeat_limit > 0 and entry.count >= self.repeat_limit: return 'Blocked: per-key limit'
        if entry.elapsed < self.repeat_interval: return 'Blocked: interval'
        return 'Passes this gate only'

@dataclass(frozen=True)
class FighterSnapshot:
    slot: str
    base: int
    character_id: int
    action_raw: int
    action_secondary_raw: int
    action_clock: float
    delta: float
    gate_2118: int
    gate_211c: int
    collision: Collision

    @property
    def clock_gate_clear(self): return self.gate_2118 == self.gate_211c == 0

    def export(self):
        return dict(atlas_version=F.ATLAS_VERSION, expected_dol_sha1=F.DOL_SHA1,
                    verification='Static interpretation; game ID and actor/packet checks only; non-atomic',
                    **asdict(self), packet_phase=self.collision.phase)


def decode_fighter(slot, base, block, gates=None):
    """Decode supplied bulk bytes. No partial-data defaults or pointer derefs."""
    if slot not in SLOT_INDEX or not valid_range(base, F.FIGHTER_PREFIX) or base in BAD_PTRS:
        raise SnapshotError('Invalid fighter slot/base')
    if block is None or len(block) < F.FIGHTER_PREFIX:
        raise SnapshotError('Incomplete fighter block')
    if gates is None and len(block) >= F.GATES+8: gates = block[F.GATES:F.GATES+8]
    if gates is None or len(gates) != 8: raise SnapshotError('Clock gate words unavailable')
    cid = u(block, 0x14)
    if u(block, 4) != SLOT_INDEX[slot] or cid not in CHAR_NAMES or not 0 < u(block, 0x24) <= 80000:
        raise SnapshotError('Fighter identity not validated (aliased giant slots may be unavailable)')
    p = block[F.PACKET:F.PACKET+F.PACKET_SIZE]
    delta_ptr, geo, shape, companion, capacity = struct.unpack_from('>5I', p, 0x2A0)
    if (delta_ptr, shape, companion, capacity) != (base+F.DELTA, base+F.SHAPES, base+F.COMPANION, F.CAPACITY) or geo not in (1, 2):
        raise SnapshotError('Direct packet layout not validated')
    ledger = tuple(LedgerEntry(i, s(p,0x98+4*i), s(p,0x118+4*i), u(p,0x198+4*i), f(p,0x218+4*i)) for i in range(F.LEDGER_CAPACITY))
    collision = Collision(u(p), f(p,4), f(p,8), s(p,0xC), s(p,0x10), f(p,0x14),
                          u(p,0x1C), u(p,0x20), u(p,0x28), u(p,0x7C), geo, shape, companion, delta_ptr, capacity, ledger)
    return FighterSnapshot(slot,base,cid,u(block,0x1E8),u(block,0x1EC),f(block,F.ACTION_CLOCK),f(block,F.DELTA),u(gates),u(gates,4),collision)


class AtlasReader:
    """On-demand selected-slot reader using existing slot/HUD conventions."""
    def __init__(self, read, mem2_ready=lambda: False, hud_provider=None):
        self.read, self.mem2_ready, self.hud_provider = read, mem2_ready, hud_provider

    def exact(self, a, n):
        if not valid_range(a,n) or (a >= 0x90000000 and not self.mem2_ready()):
            raise SnapshotError('RAM range or MEM2 mapping unavailable')
        try: b = self.read(a,n)
        except Exception as e: raise SnapshotError('Dolphin read failed') from e
        if b is None or len(b) != n: raise SnapshotError('Incomplete Dolphin read')
        return bytes(b)

    def word(self,a): return u(self.exact(a,4))

    def sample(self,slot):
        if slot not in SLOT_ADDR: raise SnapshotError('Unknown slot')
        if self.exact(0x80000000,6) != F.GAME_ID: raise SnapshotError('US game ID not verified (STKE08 required)')
        director = self.word(DIRECTOR)
        if not valid_range(director,0x10) or self.word(director+0xC) != 4:
            raise SnapshotError('Waiting for battle phase 4')
        address = SLOT_ADDR[slot]
        root = self.word(address)
        if root in BAD_PTRS or not valid_range(root,0x30): raise SnapshotError('Fighter pointer unavailable')
        # The HUD base is only a hint; a live root or one-level relationship must corroborate it.
        base = root
        relation = None
        if self.hud_provider:
            try:
                hint = (self.hud_provider() or {}).get(slot,{}).get('base')
            except Exception: hint = None
            if hint != root and valid_range(hint,F.FIGHTER_PREFIX) and hint not in BAD_PTRS:
                root_head = self.exact(root,0x30)
                relation = next((off for off in INDIR_PROBES if u(root_head,off)==hint),None)
                if relation is not None: base = hint
        block = self.exact(base,F.FIGHTER_PREFIX)
        gates = self.exact(base+F.GATES,8)
        snap = decode_fighter(slot,base,block,gates)
        head = self.exact(base,0x18)
        if (u(head,4)!=SLOT_INDEX[slot] or u(head,0x14)!=snap.character_id or
            self.word(address)!=root or (relation is not None and self.word(root+relation)!=base) or
            self.word(DIRECTOR)!=director or self.word(director+0xC)!=4 or self.exact(0x80000000,6)!=F.GAME_ID):
            raise SnapshotError('Scene or actor changed during read')
        return snap
