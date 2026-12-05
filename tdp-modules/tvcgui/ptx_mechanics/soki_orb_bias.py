"""Experimental Soki-only native effect SEQ orb-color selector.
No global RNG, actor resource, or spawn-count edits. Original script must match.
"""
import json, pathlib, struct, time
from .memory import ROOT,DIRECTOR,MODE,SLOTS,Reject,valid,word
M={'seq_file': 'eft/chr/yuk/1000.seq', 'seq_size': 52848, 'sha256': 'cb2f3b3c8caf32c81cb0ba9c6ab5cd51d07fe4d681d6fdc95a0cd17dc44206f7', 'start': 43300, 'original_hex': '16502c0000000130000000222b000000000000000000002b0000006404022c0000000130000000222b00000000000032001000000000002004012c0000000130000000222b00000000000000000c00000000005804022c0000000130000000222b0000000000004b001000000000002004012c0000000130000000222b00000000000001000c00000000002004012c0000000130000000222b00000000000002000c000000000004', 'regions': [{'start': 0, 'hex': '000000020000005c00000040000000000132000000000018'}, {'start': 43216, 'hex': '0401082c000043e40000000404022c0000000014000000082b00000000000015000e00000000001004010c2c00004618000000080500080c0000002c00004618000000040402082b0000000b001000000000013c'}, {'start': 43468, 'hex': '1515042c0000430c0000000400000000000000000000001c000015040000156c0901091c0406000a0406002c000046180000000404010c2b000000000401082c000043e40000000404022c000000001400000008'}, {'start': 46896, 'hex': '0401052c00000338000000220401062c00000130000000220401072b000000000003000009030020000002580402062b'}]}
START=M['start']; ORIGINAL=bytes.fromhex(M['original_hex']); NATURAL=(50,25,25)
REGIONS=[(r['start'],bytes.fromhex(r['hex'])) for r in M['regions']]
ANCHORS=[(o,b[:32]) for o,b in REGIONS if o]

def block(weights):
    if len(weights)!=3 or any(type(n) is not int or not 0<=n<=100 for n in weights) or sum(weights)!=100:
        raise Reject('Enter three whole percentages totaling 100')
    out=bytearray(ORIGINAL)
    for p,n in ((0xa950,weights[0]),(0xa988,weights[0]+weights[1])):
        struct.pack_into('>I',out,p-START,n)
    if 100 in weights:
        # Preserve native random call and all branches; all outcomes become the chosen type.
        for p in (0xa96c,0xa9a4,0xa9c0):struct.pack_into('>I',out,p-START,weights.index(100))
    return bytes(out)

def matches(read,base,expected=ORIGINAL):
    if not valid(base,M['seq_size']):return False
    for off,raw in REGIONS:
        actual=read(base+off,len(raw))
        if actual!=raw:
            if not (off==0 and actual and len(actual)==len(raw) and actual[:12]==raw[:12] and actual[16:]==raw[16:] and 0x80000000<=struct.unpack_from('>I',actual,12)[0]<0x81800000 and struct.unpack_from('>I',actual,12)[0]%4==0):return False
    return read(base+START,len(expected))==expected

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

class OrbBias:
    def __init__(self,read,write,emit):
        self.read,self.write,self.emit=read,write,emit
        self.base=None;self.current=NATURAL;self.context=None;self.locked=False;self.pending=None;self.scanner=None;self.hits=[];self.status='Natural • estimated 50/25/25';self.last_error=None
    @staticmethod
    def identity(s):return (s['director'],s['mode'],tuple(sorted((a['slot'],a['base'],a['character_id']) for a in s['actors'])))
    def guard(self,s,idle=False):
        if not s or self.identity(s)!=self.context:raise Reject('Battle or fighters changed')
        r=self.read;d=int(s['director'],16)
        if not valid(d,64) or r(0x80000000,6)!=b'STKE08' or word(r,DIRECTOR)!=d or word(r,MODE)!=s['mode'] or word(r,d+12)!=4:raise Reject('Battle changed')
        sokis=[a for a in s['actors'] if a['character_id']==21]
        if not sokis:raise Reject('No live Soki')
        for a in sokis:
            p=int(a['base'],16);i=SLOTS.index(a['slot'])
            if not valid(p,0x4664) or word(r,ROOT+8*i)!=p or word(r,p+4)!=i or word(r,p+0x14)!=21:raise Reject('Soki identity changed')
            if idle:
                if word(r,p+0x4618)!=0 or word(r,p+0x4638)!=0:raise Reject('Wait until existing orbs are cleared and special actions end')
                if word(r,p+0x44a0)==1 and (word(r,p+0x1e8)!=1 or word(r,p+0x20c)!=0 or any(word(r,p+o) for o in (0x1204,0x1210,0x211c,0x2120,0x4488))):raise Reject('Stand idle to apply orb bias')
    def cancel(self):self.pending=None;self.scanner=None;self.hits=[]
    def invalidate(self,reason):
        self.cancel();self.base=None;self.context=None
        if self.current!=NATURAL or self.locked:self.locked=True;self.status='Script context lost • restart game before further orb edits'
        else:self.status='Natural • '+str(reason)
        self.emit('orb_bias_context_lost',reason=str(reason),modified=self.current!=NATURAL)
    def request(self,s,weights):
        weights=tuple(weights);block(weights)
        if self.locked:raise Reject('Script uncertain; restart game')
        if not s:raise Reject('Waiting for live Soki')
        if self.identity(s)!=self.context:
            if self.current!=NATURAL:self.invalidate('Battle changed');raise Reject(self.status)
            self.cancel();self.base=None;self.context=self.identity(s)
        self.guard(s);self.emit('orb_bias_requested',weights=weights)
        if weights==NATURAL and self.current==NATURAL:self.cancel();self.status='Natural • estimated 50/25/25';return
        self.pending=weights;self.last_error=None
        if self.base is None and self.scanner is None:self.scanner=scan(self.read);self.hits=[];self.status='Finding native effect script…'
        else:self.status='Queued • stand idle; clear existing orbs'
    def apply(self,s,weights):
        if self.locked or self.base is None:raise Reject('Locate one verified native script first')
        self.guard(s,idle=True);old=block(self.current);goal=block(weights)
        if not matches(self.read,self.base,old):self.locked=True;raise Reject('Script changed; restart game')
        if old!=goal:
            self.guard(s,idle=True)
            addr=self.base+START
            if self.read(addr,len(old))!=old:raise Reject('Script changed before write')
            self.locked=True;self.emit('orb_bias_write_attempt',address=hex(addr),old_weights=self.current,new_weights=weights)
            if not self.write(addr,goal) or not matches(self.read,self.base,goal):raise Reject('Script write uncertain; restart game')
            self.current=weights;self.locked=False
        self.pending=None;self.status='READY • '+('/'.join(map(str,weights)))+' verified; spawn new orbs now'
        self.emit('orb_bias_applied',weights=weights,address=hex(self.base+START))
    def tick(self,s):
        if self.locked:return
        if self.context is not None and self.identity(s)!=self.context:self.invalidate('Battle changed');return
        if self.scanner is None and self.pending is None:
            if self.current!=NATURAL:
                try:
                    if not matches(self.read,self.base,block(self.current)):self.invalidate('Modified script readback changed')
                except Exception as e:self.invalidate(e)
            return
        try:
            self.guard(s)
            if self.scanner is not None:
                until=time.monotonic()+.006
                for _ in range(12):
                    event,v=next(self.scanner)
                    if event=='found':self.hits.append(v)
                    elif event=='progress':self.status=f'Finding native effect script… {v:.0%}'
                    elif event=='done':
                        self.scanner=None;self.emit('orb_bias_scan',hits=[hex(x) for x in self.hits],unread_chunks=v)
                        if len(self.hits)!=1 or v:self.status=f'Scan blocked: {len(self.hits)} matches, {v} unread chunks';self.cancel();return
                        self.base=self.hits[0];break
                    if time.monotonic()>until:break
                if self.scanner is not None:return
            if self.pending is not None:self.apply(s,self.pending)
        except Exception as e:
            self.status=str(e)
            if self.last_error!=self.status:self.emit('orb_bias_blocked',reason=self.status);self.last_error=self.status
            if self.locked:self.cancel()
    def stop(self,s,immediate=False):
        self.cancel()
        if self.current==NATURAL and not self.locked:self.status='Natural • estimated 50/25/25';return True
        if self.locked or not s:self.status='Restoration unverified; restart game';return False
        try:
            if immediate:self.apply(s,NATURAL)
            else:self.request(s,NATURAL)
            return self.current==NATURAL
        except Exception as e:self.status=f'Restore blocked: {e}; restart game if closing';return False
