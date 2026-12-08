"""Spawned object packet display evidence, not a hit/damage decision.
US DOL: 8007c4a8/c4c0 (sphere), 8007c548/c560 (line),
8007c8e0/c8e4 (update), 8007e180/e184 and e1e0/e1e4 (test),
8007f238/f23c (register), 8007f344/f34c (resolve).
Only the embedded storage layout and live actor association are accepted.
"""
from dataclasses import dataclass
import math
import struct
from .snapshot import valid_range

HEADER_OFFSET = 0x30
HEADER_SIZE = 0x318 - HEADER_OFFSET
STRIDES = {1: 0x18, 2: 0x40}
STORAGE = {1: 0xA38, 2: 0xD38}

@dataclass(frozen=True)
class SpawnPacket:
    linked: int
    owner: int
    target: int
    flags: int
    delay: float
    duration: float
    geometry_type: int
    shape_ptr: int
    count: int
    registrations: int
    damage_raw: int
    repeat_limit: int
    total_limit: int
    repeat_interval: float

    @property
    def active(self):
        return self.flags & 3 == 1

    @property
    def phase(self):
        if self.flags & 2: return 'Inhibited'
        if self.active: return 'Active'
        if math.isclose(self.duration, -.1, abs_tol=1e-7): return 'Expired'
        if self.duration == -1: return 'Idle'
        if self.delay >= 0: return 'Pending'
        return 'Inactive'

    def eligibility(self, records):
        """None means unsupported/unreadable. Negative-radius special route
        precedes ordinary shape tests in native 800714EC; never hide it.
        """
        stride = STRIDES[self.geometry_type]
        if records is None or len(records) != self.count * stride: return None
        result = []
        for off in range(0, len(records), stride):
            flags = struct.unpack_from('>I', records, off)[0]
            radius = struct.unpack_from('>f', records, off+stride-4)[0]
            if not math.isfinite(radius) or radius < 0: return None
            result.append((flags, bool(self.active and flags & 3 == 3)))
        return tuple(result)


def decode_header(blob, linked, expected_owner):
    if not blob or len(blob) != HEADER_SIZE or not valid_range(linked,0x1544): return None
    if not expected_owner or not valid_range(expected_owner,4): return None
    def u(off): return struct.unpack_from('>I',blob,off-HEADER_OFFSET)[0]
    def s(off): return struct.unpack_from('>i',blob,off-HEADER_OFFSET)[0]
    def f(off): return struct.unpack_from('>f',blob,off-HEADER_OFFSET)[0]
    owner,target = u(0x30),u(0x34)
    if owner != expected_owner: return None
    typ,ptr,count = u(0x308),u(0x30c),u(0x314)
    if typ not in STRIDES or not 1 <= count <= 32: return None
    if (u(0x304),ptr,u(0x310)) != (linked+0x50,linked+STORAGE[typ],0): return None
    if ptr+count*STRIDES[typ] > linked+0x1544: return None
    delay,duration,interval = f(0x68),f(0x6c),f(0x78)
    if not all(math.isfinite(x) for x in (delay,duration,interval)): return None
    return SpawnPacket(linked,owner,target,u(0x64),delay,duration,typ,ptr,count,u(0xe0),u(0x8c),s(0x70),s(0x74),interval)

@dataclass(frozen=True)
class SpawnStats:
    objects: int = 0
    allocated: int = 0
    eligible: int = 0
    filtered: int = 0
    fallback: int = 0

    def observe(self, flags):
        if flags is None: return SpawnStats(self.objects,self.allocated,self.eligible,self.filtered,self.fallback+1)
        allocated = sum(bool(raw & 1) for raw,eligible in flags)
        eligible = sum(active for raw,active in flags)
        return SpawnStats(self.objects+1,self.allocated+allocated,self.eligible+eligible,self.filtered+allocated-eligible,self.fallback)
