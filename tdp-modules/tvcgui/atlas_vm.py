"""Read-only shared SEQ operand grammar and bounded decoder, verified against STKE08.
No arbitrary script execution, patching, or guessed unknown instruction lengths.
"""
from dataclasses import dataclass
import struct
from atlas_flow import relative_target

EXTRA = {
 0x0000:(0x80163CB4,'Stop all script contexts','80163CB4–80163D00: owner+4=240; clears each context PC, +0x78, +0x08 and +0x64; returns zero.'),
 0x0001:(0x80163D04,'Stop this script context','80163D04–80163D78: clears this context PC and repeat pointer; inline mode 0 also clears +0x78/+0x08; owner+4=240 if no context PCs remain.'),
 0x0004:(0x80163D94,'Yield with resolved wait','80163D94–80163DB4: resolves one operand, saves next PC at +0, stores value at +0x74, returns zero.'),
 0x0006:(0x80163DD0,'Repeat instruction block','80163DD0–80163EF8: resolve count and delay; read inline body instruction count. Nonzero delay: one pass then save PC and wait; zero delay: all positive repetitions in same call. A cleared repeat pointer aborts delayed loop.'),
 0x0008:(0x80163F10,'Set another context PC','80163F10–80163F5C: resolves context index and relative PC, sets owner context[index]+0 and clears its +0x74.'),
 0x000A:(0x80163F60,'Gate on owner update counter','80163F60–80163F88: compares owner+0x78 unsigned against resolved threshold; below threshold returns zero, otherwise returns next PC.'),
 0x000B:(0x80163F8C,'Query status into result','80163F8C–80163FCC: inline mode 0 calls 8017894C, mode 1 calls 80078930; stores return to +0x6C and +0x70. Helper gameplay meaning incomplete.'),
 0x0403:(0x80164A3C,'Bitwise AND result','80164A3C–80164A68: AND two resolved operands, writes context+0x6C without writing either input.'),
 0x0017:(0x801641E0,'Random relative switch','801641E0–8016421C: inline count, calls 8014C9CC with (0,count), indexes branch table; zero entry skips table. RNG helper range still to verify.'),
}
GLOBALS={0x22:0x80478180,0x23:0x80472800,0x24:0x804737F0,0x26:0x803EB7D8,0x29:0x803EFB40}
OPERANDS=[('00–20','Context word slot','context + 4 × selector','8016353C–8016354C'),('22,23,24,26,29','Fixed global base','address from native selector helper','80163440–801634B8'),('2B','Inline 32-bit literal','next word (raw bits)','80163564–80163570'),('2C','Indirect base + byte offset','inline offset + pointer from slot, global base or recursively resolved operand','80163574–801635EC'),('2D','SEQ vector','0x8048B2F8 + 12 × index; index < 16','801635F0–80163634; assertion 80354164'),('2E','SEQ matrix','0x8048B3B8 + 48 × index; index < 4','80163638–8016367C; assertion 8035418F'),('2F','Local array direct','owner[+0x7C] + 4 × index; index < owner[+0x80]','80163680–801636C4; assertion 803541BA'),('30','Local array indirect','same array, index from nested operand','801636C8–8016371C; assertion 803541EC')]
SCHEDULER=[('80179440–80179458','Top-byte dispatch','Fetch opcode; group byte × 4 indexes 80387F60.'),('80178F9C','Context iteration','Owner +0x30 context count; pointers from owner+0x10.'),('80179140–80179184','Wait handling','Context slot 29 (+0x74): negative skips main PC; positive decremented; zero resumes.'),('80179190–801791D8','Run until yield','Read saved PC, increment owner+0x78, repeatedly dispatch and save nonzero returned PCs.'),('801791E4–80179208','Secondary stream','Context slot 30 (+0x78) dispatches separately; exact stream purpose not established.'),('80163DD0–80163E90','Delayed repeat','Resolve count/delay, execute body instruction count once, decrement repeat count and save repeat PC or end PC; set wait.'),('80163E94–80163EF8','Immediate repeat','Execute body instruction count for each positive remaining repetition in same call.'),('80163F00–80163F08','Clear repeat','Clear context +0x64/+0x68; advance PC.')]
# Native word anchors for every new code region. Full DOL fingerprint is also verified by atlas.get_dol.
ANCHORS={0x80163DD0:0x90A40064,0x80163DE0:0x4BFFF97D,0x80163E10:0x41820084,0x80163E3C:0x4E800421,0x80163E70:0x901D0068,0x80163E88:0x935D0074,0x80163ECC:0x4E800421,0x80163EE8:0x901D0068,0x801791B8:0x48000289,0x8017916C:0x480002F1,0x801634F0:0x5400063E,0x80163784:0x541AC63E,0x80163564:0x38060004,0x80163618:0x801F0004,0x80163660:0x801F0004,0x801636AC:0x801F0004,0x80163704:0x807E0000}
def verify(d):
 for a,w in ANCHORS.items():
  if d.u32(a)!=w:raise ValueError(f'Unexpected VM instruction at {a:08X}')
 for a,term in [(0x80354164,b'SEQVEC_MAX'),(0x8035418F,b'SEQMTX_MAX'),(0x803541BA,b'sizeLocArr'),(0x803541EC,b'sizeLocArr')]:
  if term not in d.bytes_at(a,64).split(b'\0')[0]:raise ValueError(f'Unexpected VM assertion at {a:08X}')

class DecodeError(ValueError): pass
@dataclass(frozen=True)
class Instruction:
 offset:int; opcode:int; length:int; text:str; targets:tuple=()

def signed(w):return w if w<0x80000000 else w-0x100000000
class Decoder:
 def __init__(self, data,base=0):self.data=data;self.base=base
 def word(self,p):
  i=p-self.base
  if i<0 or i%4 or i+4>len(self.data):raise DecodeError(f'Truncated or unaligned word at {p:08X}')
  return struct.unpack_from('>I',self.data,i)[0]
 def operand(self,p,selector,depth=0):
  if depth>8:raise DecodeError('Operand nesting limit')
  if selector<=0x20:return f'slot[{selector:02X}]',p+4
  if selector in GLOBALS:return f'global@{GLOBALS[selector]:08X}',p+4
  if selector==0x2b:
   w=self.word(p+4);return f'{signed(w)} (0x{w:08X})',p+8
  if selector==0x2c:
   off=self.word(p+4);sel=self.word(p+8)
   if sel<=0x20:base=f'ptr(slot[{sel:02X}])';end=p+12
   elif sel in GLOBALS:base=f'{GLOBALS[sel]:08X}';end=p+12
   elif sel>0x2a:base,end=self.operand(p+8,sel&255,depth+1);base=f'ptr({base})'
   else:raise DecodeError(f'Unsupported indirect base {sel:X}')
   return f'mem[{base}+0x{off:X}]',end
  if selector in (0x2d,0x2e,0x2f):
   i=self.word(p+4);name,limit={0x2d:('vec',16),0x2e:('matrix',4),0x2f:('local',None)}[selector]
   if limit is not None and i>=limit:raise DecodeError(f'{name} index out of range: {i}')
   return f'{name}[{i}]',p+8
  if selector==0x30:
   a,end=self.operand(p+4,self.word(p+4)&255,depth+1);return f'local[{a}]',end
  raise DecodeError(f'Unknown operand selector {selector:02X} at {p:08X}')
 def one(self,p):return self.operand(p,self.word(p)&255)
 def pair(self,p):
  w=self.word(p);a,end=self.operand(p,(w>>8)&255)
  # Compact first operand shares the descriptor with the second. An extended
  # first operand puts the second selector in the high byte of a new word.
  if end==p+4 and (w>>8)&255 in (*range(0x21),*GLOBALS):b,end=self.operand(p,w&255)
  else:b,end=self.operand(end,self.word(end)>>24)
  return a,b,end
 def instruction(self,p):
  w=self.word(p);op=w>>16;end=p+4;targets=()
  if op in (0x0000,0x0002,0x0003,0x0007,0x0028):text={0:'stop all contexts',2:'return zero',3:'yield',7:'clear repeat',0x28:'advance'}[op]
  elif op in (1,5,0x000b):
   v=self.word(end);end+=4;text={1:'stop context mode',5:'yield for',11:'query status mode'}[op]+f' {signed(v)}'
  elif op in (4,10,0x18):
   a,end=self.one(p);text={4:'yield for',10:'gate on owner counter',0x18:'jump via'}[op]+' '+a
  elif op==6:
   a,b,end=self.pair(p);n=self.word(end);end+=4;text=f'repeat count={a}, delay={b}, body instructions={n} (header only)'
  elif op==8:
   a,end=self.one(p);t=relative_target(end,self.word(end));end+=4;targets=(t,);text=f'set context {a} PC to {t:08X}'
  elif 0x0c<=op<=0x15:
   t=relative_target(end,self.word(end));end+=4;targets=(t,);text=f'branch {op:04X} -> {t:08X}'
  elif op in (0x16,0x17):
   a,end=self.one(p) if op==0x16 else ('random',p+4);n=self.word(end);end+=4
   if n>4096 or n>(len(self.data)-(end-self.base))//4:raise DecodeError('Truncated or excessive switch table')
   stop=end+4*n;targets=tuple(relative_target(end+i*4,self.word(end+i*4)) if self.word(end+i*4) else stop for i in range(n));end=stop;text=f'switch {a} ({n} entries)'
  elif op in (0x0401,0x0402,0x0403,0x0404,0x0405,0x0409,0x0500,0x0502):
   a,b,end=self.pair(p)
   if op in (0x0500,0x0502):
    c,end=self.one(end);text=f'{a} = {b} '+('+' if op==0x0500 else '*')+f' {c}'
   else:text={0x0401:f'{a} = {b}',0x0402:f'result = {a} - {b}',0x0403:f'result = {a} & {b}',0x0404:f'{a} = ~{b}',0x0405:f'{a} = -{b}',0x0409:f'{a} = signed16({b})'}[op]
  elif op in (0x0406,0x0407):a,end=self.one(p);text=a+('++' if op==0x0406 else '--')
  elif op in (0x040a,0x040b):
   a,end=self.one(p);t=relative_target(end,self.word(end));end+=4;targets=(t,);text=f'if {a} '+('==' if op==0x040a else '!=')+f' 0 -> {t:08X}'
  elif op==0x16fc:
   a,end=self.one(p);mode=self.word(end);table=self.word(end+4)
   if mode not in (0,1):raise DecodeError('Unmapped table-read mode')
   end+=8;text=f'result = table@{table:08X}[{a}] ({"word" if mode==0 else "float"})'
  elif op==0x1650:
   a,b,end=self.pair(p);c,end=self.one(end);text=f'{a} = random({b}, {c})'
  else:raise DecodeError(f'Unmapped opcode {op:04X} at {p:08X}; decoding stopped')
  return Instruction(p,op,end-p,text,targets)
 def linear(self,start,max_instructions=256):
  if not 1<=max_instructions<=4096:raise ValueError('Instruction limit 1–4096')
  p=start;rows=[]
  for _ in range(max_instructions):
   if p==self.base+len(self.data):return rows,'End of supplied bytes'
   try:r=self.instruction(p)
   except DecodeError as exc:return rows,str(exc)
   rows.append(r);p+=r.length
  return rows,'Instruction limit reached'

def demo_repeat(count,delay,body_count):
 """Constrained mathematical illustration, not a game VM or patch generator."""
 if not (1<=count<=10000 and 0<=delay<=3600 and 1<=body_count<=1000):raise ValueError('Positive count/body and bounded nonnegative delay required')
 return {'body_dispatches':count*body_count,'scheduler_passes':count if delay else 1,'max_dispatches_per_pass':body_count if delay else count*body_count,'nominal_wait_ticks':count*delay}
