"""Omotchama production choreography. Only animation-native attacks are permitted."""
import time, struct
from .memory import ROOT,DIRECTOR,MODE,SLOTS,Reject,valid,word
from .ya2_actor_guard import snapshot as actor_snapshot
CID=28
M={'seq_size': 72928, 'start': 61340, 'original_hex': '000000080000003c00000005ffffffff0000000900000078000000080000001e00000006ffffffff000000080000003c00000005ffffffff000000090000005a000000080000003c00000007ffffffffffffffffffffffff000000080000001e00000006ffffffff0000000900000096000000080000003c00000007ffffffff000000090000005a000000080000001e00000005ffffffff000000080000001e00000005ffffffffffffffffffffffff000000080000003c00000007ffffffff0000000900000078000000080000003c00000005ffffffff000000080000001e00000005ffffffff0000000900000078000000080000003c00000007ffffffffffffffffffffffff', 'regions': [{'start': 38384, 'hex': '0901042c00000330000000220401052c000001e8000000040401062b000000000a01132c000005b00000002216500a2b000000000000002b0000000304010b2b0000000004010c2b0000000004010d2b'}, {'start': 40280, 'hex': '0401080a050208080000002b0000000b050208080000002b000000020502090b0000002b00000002050009080000000916fc0009000000000000ef9c0401081c0406000916fc0009000000000000ef9c0401091c0402082bffffffff000d000000000554001600080000000a0000003000000080000000d00000012000000170000001c0000002540000036c00000448000004b4000c0000'}, {'start': 42944, 'hex': '2b00000000000000000000040000001c00050000ffffffff0901202b0000000004012c000000460c000000042b0000000000000000000000000b000000000000'}, {'start': 61296, 'hex': '0000002409011e2b0000000004011d2b0000000009030000ffffb850000c0000000000040002000000020000'}, {'start': 61604, 'hex': '00000008000000020000000000000000000000020000000400000080000000100000001000000004ff64ffffff64ff00000000000000000a0000000000000000'}, {'start': 40952, 'hex': '0402092bffffffff000e00000000001c0d04032b00000004000000000004001c000c000000000008000400090406000b000c0000fffff928'}, {'start': 41036, 'hex': '0402092bffffffff000e0000000000e40d04032b00000005000000000004001c09012c000000033000000022040000000e09080309012c0000000338000000220800000004012c0000000130000000222b0000000000000004012c0000000134000000222b0000000000000008012c0000000230000000222b0000000000000008012c0000000234000000222b000000433400000a02000f3f8000003f8000003f8000000a012c00000005b0000000220f00000001052b0000000000040000000000001a000000000d04032b00000006000000000004001c0d04032b00000007000000000004001c000c000000000008000400090406000b000c0000fffff80c'}, {'start': 41388, 'hex': '0402092bffffffff000e0000000000640d04032b00000008000000000004001c0d04032b00000009000000000004001c0d04032b0000000a000000000004001c0d04032b0000000b000000000004001c0d04032b0000000c000000000004001c000500000000000a000c000000000008000400090406000b000c0000fffff72c'}]}
START=M['start']; ORIGINAL=bytes.fromhex(M['original_hex']); ROW=88
REGIONS=[(r['start'],bytes.fromhex(r['hex'])) for r in M['regions']]; ANCHORS=[(o,b[:32]) for o,b in REGIONS]
NATURAL=-1; NATIVE_ATTACK=0xffffffff; END=(NATIVE_ATTACK,NATIVE_ATTACK)
ATTACK_NAMES={5:'Palm',6:'Headbutt',7:'Sumo Slam'}
COMMAND_NAMES={**ATTACK_NAMES,8:'Approach opponent',9:'Stay by Yatterman-2'}
MAX_WAIT=3600

def native_schedule(template):
    if type(template) is not int or template not in (0,1,2):raise Reject('Unknown native template')
    row=tuple(struct.iter_unpack('>II',ORIGINAL[template*ROW:(template+1)*ROW]))
    if len(row)!=11 or row[-1]!=END:raise Reject('Unexpected native terminator')
    return row[:-1]

def preset_schedule(name):
    if name=='Aggressive':return tuple((c,30 if c==8 else NATIVE_ATTACK) for c in (8,5,8,6,8,7,8,5,8,7))
    if name=='Bodyguard':return ((9,150),(8,60),(5,NATIVE_ATTACK),(9,150),(8,60),(6,NATIVE_ATTACK),(9,150),(8,60),(7,NATIVE_ATTACK),(9,150))
    if name=='Palm barrage':return tuple((8,30) if i%2==0 else (5,NATIVE_ATTACK) for i in range(10))
    raise Reject('Unknown preset')

def schedule_block(commands):
    if type(commands) is not tuple or len(commands)!=10:raise Reject('Exactly ten command slots required')
    prior=None; count=0
    for pair in commands:
        if type(pair) is not tuple or len(pair)!=2 or any(type(x) is not int for x in pair):raise Reject('Invalid command pair')
        c,n=pair
        if c in ATTACK_NAMES:
            if prior!=8:raise Reject('Each attack must immediately follow Approach opponent')
            if n!=NATIVE_ATTACK:raise Reject('Attack timing must be Native (custom timing can freeze Omotchama)')
            count+=1
        elif c==8:
            if n not in (30,60):raise Reject('Approach accepts native parameters 30 or 60; not a verified delay')
        elif c==9:
            if not 1<=n<=MAX_WAIT:raise Reject('Stay duration must be 1–3600 frames')
        else:raise Reject('Unknown command')
        prior=c
    if not 1<=count<=5:raise Reject('Choose one to five attacks')
    return b''.join(struct.pack('>II',*p) for p in (*commands,END))*3

def block(pattern):
    if type(pattern) is int and pattern in (-1,0,1,2):
        return ORIGINAL if pattern==-1 else ORIGINAL[pattern*ROW:(pattern+1)*ROW]*3
    if type(pattern) is tuple:return schedule_block(pattern)
    raise Reject('Choose Natural, native A/B/C or a custom schedule')

def pattern_name(pattern):
    if type(pattern) is int:return 'Natural' if pattern==-1 else 'Pattern '+'ABC'[pattern]
    return 'Custom / '+str(sum(c in ATTACK_NAMES for c,n in pattern))+' attacks'

def matches(read,base,expected=ORIGINAL):
    return valid(base,M['seq_size']) and all(read(base+o,len(b))==b for o,b in REGIONS) and read(base+START,len(expected))==expected

def scan(read,ranges=((0x90000000,0x94000000),(0x80004000,0x81800000)),chunk=0x10000):
    overlap=max(len(b) for _,b in ANCHORS)-1;seen=set();miss=0;done=0;total=sum(b-a for a,b in ranges)
    for start,end in ranges:
        tail=b''
        for addr in range(start,end,chunk):
            n=min(chunk,end-addr)
            try:b=read(addr,n)
            except Exception:b=None
            if not b or len(b)!=n:tail=b'';miss+=1
            else:
                buf=tail+bytes(b)
                for off,anchor in ANCHORS:
                    pos=0
                    while True:
                        hit=buf.find(anchor,pos)
                        if hit<0:break
                        pos=hit+1;base=addr-len(tail)+hit-off
                        if hit+len(anchor)<=len(tail) or base in seen:continue
                        if matches(read,base):seen.add(base);yield 'found',base
                tail=buf[-overlap:]
            done+=n;yield 'progress',done/total
    yield 'done',miss

class Omotchama:
    def __init__(self,read,write,emit):
        self.read,self.write,self.emit=read,write,emit;self.base=None;self.current=-1;self.context=None;self.locked=False;self.pending=None;self.scanner=None;self.hits=[];self.status='Natural / unmodified';self.last_error=None;self.next_check=0.0;self.next_attempt=0.0
    @staticmethod
    def identity(s):return (s['director'],s['mode'],tuple(sorted((f['slot'],f['base'],f['character_id']) for f in s['actors'])))
    def guard(self,s,idle=False):
        if not s or self.identity(s)!=self.context:raise Reject('Battle or fighters changed')
        r=self.read;d=int(s['director'],16)
        if s['mode']!=11 or not valid(d,64) or r(0x80000000,6)!=b'STKE08' or word(r,DIRECTOR)!=d or word(r,MODE)!=11 or word(r,d+12)!=4:raise Reject('Training battle (observed mode 11) required')
        fighters=[f for f in s['actors'] if f['character_id']==CID]
        if not fighters:raise Reject('No Yatterman-2')
        if idle:
            # Validate registry only for a pending write, never for passive UI sampling.
            probe=actor_snapshot(r)
            if int(probe['director'],16)!=d or probe['mode']!=s['mode'] or {(a['slot'],int(a['base'],16),a['cid']) for a in probe['fighters']}!={(a['slot'],int(a['base'],16),a['character_id']) for a in s['actors']}:raise Reject('Battle changed during summon check')
            if probe['actors'] or not probe['pool_read'] or probe['unread_actors']:raise Reject('Wait until tracked summons/attack objects are gone')
        for f in fighters:
            p=int(f['base'],16);i=SLOTS.index(f['slot'])
            if not valid(p,0x4664) or word(r,ROOT+8*i)!=p or word(r,p+4)!=i or word(r,p+0x14)!=CID:raise Reject('Fighter identity changed')
            if idle and (word(r,p+0x460c)!=0 or word(r,p+0x4638)!=0 or (word(r,p+0x44a0)==1 and (word(r,p+0x1e8)!=1 or word(r,p+0x20c)!=0))):raise Reject('Stand idle; wait until Omotchama and specials end')
    def cancel(self):self.pending=None;self.scanner=None;self.hits=[]
    def invalidate(self,reason):
        self.cancel();self.base=None;self.context=None
        if self.current!=-1 or self.locked:self.locked=True;self.status='Context lost with possible edits: restart Dolphin'
        else:self.status='Natural / '+str(reason)
        self.emit('omotchama_context_lost',reason=str(reason),modified=self.current!=-1)
    def request(self,s,pattern):
        block(pattern)
        if self.locked:raise Reject('Uncertain script; restart Dolphin')
        if not s:raise Reject('Waiting for battle')
        if self.identity(s)!=self.context:
            if self.current!=-1:self.invalidate('Battle changed');raise Reject(self.status)
            self.cancel();self.base=None;self.context=self.identity(s)
        self.guard(s)
        self.emit('omotchama_requested',pattern=pattern)
        if pattern==-1 and self.current==-1:self.cancel();self.status='Natural / unmodified';return
        self.pending=pattern;self.last_error=None;self.next_attempt=0.0
        if self.base is None and self.scanner is None:self.scanner=scan(self.read);self.hits=[];self.status='Finding verified native effect script…'
        else:self.status='Queued / stand idle'
    def apply(self,s,pattern):
        if self.locked or self.base is None:raise Reject('Verified unique script required')
        self.guard(s,idle=True);old=block(self.current);goal=block(pattern)
        if not matches(self.read,self.base,old):self.locked=True;raise Reject('Native script changed; restart Dolphin')
        if old!=goal:
            self.guard(s,idle=True);addr=self.base+START
            if self.read(addr,len(old))!=old:raise Reject('Script changed before write')
            self.locked=True;self.emit('omotchama_write_attempt',address=hex(addr),old=self.current,new=pattern)
            if not self.write(addr,goal) or not matches(self.read,self.base,goal):raise Reject('Write uncertain; restart Dolphin')
            self.locked=False
        self.current=pattern
        self.pending=None;self.status='READY / '+pattern_name(pattern)
        self.emit('omotchama_applied',pattern=pattern,address=hex(self.base+START))
    def tick(self,s):
        if self.locked:return
        if self.context is not None and self.identity(s)!=self.context:self.invalidate('Battle changed');return
        try:
            now=time.monotonic()
            if self.current!=-1 and now>=self.next_check:
                self.next_check=now+0.25
                if not matches(self.read,self.base,block(self.current)):self.invalidate('Script readback changed');return
            if self.scanner is None and self.pending is None:return
            self.guard(s)
            if self.scanner is not None:
                until=time.monotonic()+.006
                for _ in range(12):
                    event,v=next(self.scanner)
                    if event=='found':self.hits.append(v)
                    elif event=='progress':self.status=f'Finding native effect script… {v:.0%}'
                    elif event=='done':
                        self.scanner=None;self.emit('omotchama_scan',hits=[hex(x) for x in self.hits],unread_chunks=v)
                        if len(self.hits)!=1 or v:self.status=f'Scan blocked: {len(self.hits)} matches, {v} unread chunks';self.cancel();return
                        self.base=self.hits[0];break
                    if time.monotonic()>until:break
                if self.scanner is not None:return
            if self.pending is not None and now>=self.next_attempt:
                self.next_attempt=now+0.25;self.apply(s,self.pending)
        except Exception as e:
            self.status=str(e)
            if self.last_error!=self.status:self.emit('omotchama_blocked',reason=self.status);self.last_error=self.status
            if self.locked:self.cancel()
    def stop(self,s,immediate=False):
        self.cancel()
        if self.current==-1 and not self.locked:return True
        try:
            if immediate:self.apply(s,-1)
            else:self.request(s,-1)
            return self.current==-1
        except Exception as e:self.emit('omotchama_restore_failed',reason=str(e));return False
