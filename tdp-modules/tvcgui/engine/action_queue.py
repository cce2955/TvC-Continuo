"""V7.35 action selector observations. Pure decoder and partial gate model.
No write path. Offsets verified at 80046948..80046B0C in the US DOL.
"""
from dataclasses import dataclass, asdict
import struct
from .snapshot import u,s,f,valid_range,SLOT_INDEX,SnapshotError
from tvcgui.core.constants import BAD_PTRS, CHAR_NAMES

SPAN=0x44DC
EPSILON=struct.unpack('>f',struct.pack('>f',.0001))[0]

def signed32(n):
    n &= 0xffffffff
    return n-0x100000000 if n&0x80000000 else n

@dataclass(frozen=True)
class QueueSlot:
    index:int
    candidate:int
    threshold:int
    auxiliary:int
    @property
    def action_candidate(self):
        # Selector adds 0x100 before character-specific helper; not commitment.
        return (self.candidate+0x100)&0xffffffff

@dataclass(frozen=True)
class ActionState:
    slot:str
    base:int
    character_id:int
    action:int
    secondary:int
    clock:float
    delta:float
    gate_2118:int
    freeze:int
    read_cursor:int
    write_cursor:int
    slots:tuple
    cursor_1ecc:int
    countdown:int
    qualification_countdown:int
    field_4468:int
    frame_operand:int
    packet_a:int
    age_operand:float
    flags_5c:int
    flags_60:int
    flags_70:int
    mailbox_raw:int
    role:int
    partner_request:int
    partner_restriction:int
    point_raw:int
    input_held:int
    input_pressed:int
    input_released:int
    command_candidate_raw:int
    accepted_candidate_raw:int

    @property
    def nonempty(self):return self.read_cursor!=self.write_cursor
    @property
    def head(self):return self.slots[self.read_cursor] if self.nonempty else None
    @property
    def fixed_operand(self):return signed32(self.frame_operand<<8)
    def qualification(self):
        """Known local branches only: excludes prior r30 and global latch.
        No prediction of execution or action commitment.
        """
        if not self.nonempty:return {'route':'Queue empty (cursors equal)','countdown_pass':False,'threshold_pass':False,'known_pass':False}
        c=self.head
        countdown=bool(self.packet_a&0x10000000) and self.freeze<=0 and self.qualification_countdown<=0
        if c.threshold==0:route='Zero threshold'; passed=True
        elif self.flags_5c&1:route='Flag +5C bit 0';passed=self.fixed_operand>=c.threshold
        elif self.age_operand>EPSILON:route='Age operand +2A8';passed=self.fixed_operand>=c.threshold
        else:
            route='State flags / distinct action'
            passed=bool((self.flags_60&0x800002) or (self.flags_70&0x800)) and not bool(self.flags_60&0x40) and self.action!=c.action_candidate and self.fixed_operand>=c.threshold
        return {'route':route,'countdown_pass':countdown,'threshold_pass':passed,'known_pass':bool(countdown or passed)}
    def export(self):
        return dict(asdict(self),nonempty=self.nonempty,fixed_operand=self.fixed_operand,qualification=self.qualification(),head_action_candidate=self.head.action_candidate if self.head else None)

def decode(slot,base,blob):
    if slot not in SLOT_INDEX or base in BAD_PTRS or not valid_range(base,SPAN) or blob is None or len(blob)<SPAN:
        raise SnapshotError('Missing or invalid action bulk read')
    cid=u(blob,0x14)
    if u(blob,4)!=SLOT_INDEX[slot] or cid not in CHAR_NAMES or not 0<u(blob,0x24)<=80000:
        raise SnapshotError('Actor identity invalid')
    r,w=u(blob,0x1ec4),u(blob,0x1ec8)
    if r not in (0,1) or w not in (0,1):raise SnapshotError('Queue cursor outside two-slot layout')
    slots=tuple(QueueSlot(i,s(blob,0x1eac+4*i),s(blob,0x1eb4+4*i),u(blob,0x1ed0+4*i)) for i in range(2))
    return ActionState(slot,base,cid,u(blob,0x1e8),u(blob,0x1ec),f(blob,0x1d8),f(blob,0x1d0),u(blob,0x2118),s(blob,0x211c),r,w,slots,s(blob,0x1ecc),s(blob,0x44d8),s(blob,0x44c8),u(blob,0x4468),u(blob,0x21c),u(blob,0x240),f(blob,0x2a8),u(blob,0x5c),u(blob,0x60),u(blob,0x70),u(blob,0x200),u(blob,0x44a4),u(blob,0x44ac),s(blob,0x44b8),u(blob,0x44a0),u(blob,0x13cc),u(blob,0x13d0),u(blob,0x13d4),u(blob,0x210c),u(blob,0x1994))
