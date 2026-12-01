"""One bulk fighter read shared by the HUD snapshot and its enrichments."""
from __future__ import annotations

from tvcgui.core.constants import SLOTS
from tvcgui.features.combat.meter import METER_CACHE
import struct

from tvcgui.platform.dolphin import addr_in_ram, prime_mem2_latch, rbytes, rd32
from tvcgui.tools.scanners.fighter_state import read_fighter
from tvcgui.tools.scanners.fighter_resolver import pick_posy_off_no_jump

GIANT_IDS = {11, 22}


def resolve_bases(last_base_by_ptr: dict, y_off_by_base: dict) -> list:
    """Read four slot pointers and refresh cached position offsets on change.

    This fast path checks the guest address range; it does not establish actor
    identity. Consumers requiring attribution must validate the fighter fields.
    """
    resolved = []
    # All four pointer slots occupy one small contiguous MEM1 range. One RPM
    # call avoids four cross-process reads per polling cycle. Fall back to the
    # individual reads if the range read is unavailable or incomplete.
    ptr_start = min(ptr_addr for _slot, ptr_addr, _team in SLOTS)
    ptr_end = max(ptr_addr for _slot, ptr_addr, _team in SLOTS) + 4
    pointer_blob = rbytes(ptr_start, ptr_end - ptr_start)
    pointer_values = {}
    if len(pointer_blob) == ptr_end - ptr_start:
        for _slot, ptr_addr, _team in SLOTS:
            offset = ptr_addr - ptr_start
            pointer_values[ptr_addr] = struct.unpack_from(">I", pointer_blob, offset)[0]

    for slotname, ptr_addr, teamtag in SLOTS:
        raw_base = pointer_values.get(ptr_addr)
        if raw_base is None:
            raw_base = rd32(ptr_addr)
        base = raw_base if raw_base is not None and addr_in_ram(raw_base) else None
        changed = base is not None and last_base_by_ptr.get(ptr_addr) != base
        if base:
            try:
                prime_mem2_latch()
            except Exception:
                pass
        if changed:
            last_base_by_ptr[ptr_addr] = base
            METER_CACHE.drop(base)
            y_off_by_base[base] = pick_posy_off_no_jump(base)
        resolved.append((slotname, teamtag, base))
    return resolved


def compute_team_giant_solo(snaps: dict) -> tuple[bool, bool]:
    """Giant fighters reuse one base for both character slots."""
    def team_solo(prefix: str) -> bool:
        c1 = snaps.get(f"{prefix}-C1")
        c2 = snaps.get(f"{prefix}-C2")
        if not c1 or (c1.get("id") or 0) not in GIANT_IDS:
            return False
        if not c2:
            return True
        b1, b2 = c1.get("base"), c2.get("base")
        return isinstance(b1, int) and isinstance(b2, int) and b1 == b2

    return team_solo("P1"), team_solo("P2")


def read_fighter_frame(base: int, y_offset: int, block_size: int):
    """Return a fighter snapshot and the bulk block supplied to its parser.

    The parser may perform individual reads when the block is incomplete, and
    the running game can update memory during a read. This is not a validated
    frame-atomic snapshot. An exception or invalid fighter returns no snapshot.
    """
    try:
        block = rbytes(base, block_size)
        snapshot = read_fighter(base, y_offset, block=block)
    except Exception as error:
        print(f"[fighter frame] read failed for base=0x{base:08X}: {error!r}")
        return None, None
    return snapshot or None, block
