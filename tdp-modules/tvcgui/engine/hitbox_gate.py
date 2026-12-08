"""Experimental V7.18 direct line-packet display gate. No writes or polling.
The original three descriptors or an opt-in full type-2 record array are read.
Geometry uses the existing center/radius projection, not full native line segments.
"""
from dataclasses import dataclass
import math
import struct
from . import fields as F
from .snapshot import valid_range, SLOT_INDEX, DIRECTOR, u
from tvcgui.core.constants import CHAR_NAMES, BAD_PTRS

# Renderer uses the center at record+0x24 and radius at +0x3c.
LEGACY_COUNT = 3
SPAN = F.SHAPES + LEGACY_COUNT * 0x40
EXTENDED_SPAN = F.SHAPES + F.CAPACITY * 0x40
SLOTS = {'P1':'P1-C1', 'P2':'P1-C2', 'P3':'P2-C1', 'P4':'P2-C2'}

@dataclass(frozen=True)
class LinePacket:
    action: int
    clock: float
    flags: int
    phase: str
    boxes: tuple

    @property
    def active(self):
        return bool(self.flags & 1) and not bool(self.flags & 2)

    def shapes(self, pending=False, expired=False, active_radius=8.0, preview_radius=4.0):
        out = []
        for i, (x,y,r,flag) in enumerate(self.boxes):
            active = self.active and flag & 3 == 3
            diagnostic = (pending and self.phase == 'Pending' or expired and self.phase == 'Expired') and bool(flag & 1)
            if not (active or diagnostic): continue
            if not all(math.isfinite(v) for v in (x,y,r)) or not 0.001 < r <= (active_radius if active else preview_radius): continue
            out.append((i,x,y,r,active))
        return out


def decode_line_packet(blob, base, slot, expected_char):
    if not blob or len(blob) not in (SPAN, EXTENDED_SPAN) or not valid_range(base,len(blob)) or base in BAD_PTRS or slot not in SLOTS:
        return None
    cid = u(blob,0x14)
    if u(blob,4) != SLOT_INDEX[SLOTS[slot]] or cid != expected_char or cid not in CHAR_NAMES or not 0 < u(blob,0x24) <= 80000:
        return None
    p=F.PACKET
    if struct.unpack_from('>5I',blob,p+0x2A0)!=(base+F.DELTA,2,base+F.SHAPES,base+F.COMPANION,F.CAPACITY):
        return None
    flags,delay,duration=struct.unpack_from('>Iff',blob,p)
    clock=struct.unpack_from('>f',blob,F.ACTION_CLOCK)[0]
    if not all(math.isfinite(v) for v in (delay,duration,clock)) or clock<0:
        return None
    if flags&2: phase='Inhibited'
    elif flags&1: phase='Active'
    elif math.isclose(duration,-.1,abs_tol=1e-7): phase='Expired'
    elif duration==-1: phase='Idle'
    elif delay>=0: phase='Pending'
    else: phase='Inactive'
    boxes=[]
    for i in range((len(blob)-F.SHAPES)//0x40):
        off=F.SHAPES+i*0x40
        x,y=struct.unpack_from('>ff',blob,off+0x24)
        r=struct.unpack_from('>f',blob,off+0x3c)[0]
        boxes.append((x,y,r,blob[off+3]))
    return LinePacket(u(blob,0x1E8),clock,flags,phase,tuple(boxes))

class SceneFence:
    """Bounded compatibility checks on the renderer's existing update lane."""
    def __init__(self): self.until=0.; self.ok=False
    def check(self,read,now):
        if now < self.until: return self.ok
        self.until=now+.25; self.ok=False
        try:
            if read(0x80000000,6)!=F.GAME_ID: return False
            d=read(DIRECTOR,4)
            if not d or len(d)!=4:return False
            ptr=u(d)
            if not valid_range(ptr,0x10):return False
            phase=read(ptr+12,4)
            self.ok=bool(phase and len(phase)==4 and u(phase)==4)
        except Exception: pass
        return self.ok


@dataclass(frozen=True)
class ComparisonStats:
    total: int = 0
    different: int = 0
    active: int = 0
    active_different: int = 0
    extended: int = 0
    extra_active: int = 0
    extra_max: int = 0
    fallback: int = 0

    def observe(self, masks, extras=None, fallback=False):
        # Only common indices are comparable; extra observations are not disagreements.
        if masks is None:
            return ComparisonStats(self.total,self.different,self.active,self.active_different,
                                   self.extended,self.extra_active,self.extra_max,self.fallback+int(fallback))
        left,right = masks
        active = bool(left or right)
        different = left != right
        return ComparisonStats(self.total+1,self.different+int(different),self.active+int(active),
                               self.active_different+int(active and different),self.extended+int(extras is not None),
                               self.extra_active+int(bool(extras)),max(self.extra_max,len(extras or ())),self.fallback)
