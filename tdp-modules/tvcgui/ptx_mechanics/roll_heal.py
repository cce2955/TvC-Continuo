"""Experimental Roll effect SEQ integer HP operand. Never writes HP or shared code."""
import json, pathlib, struct, time
from .memory import ROOT,DIRECTOR,MODE,SLOTS,Reject,valid,word
M={'seq_file': 'eft/chr/rol/1000.seq', 'seq_size': 24256, 'sha256': 'e2d1fdbed8a1f514501d5cf28116e77d77950ebb5bedccb81b188d0c4f6d168f', 'rate_offset': 14972, 'anchor_offset': 14976, 'anchor_hex': '0000000100000001000500000000000100150000ffffff184119200741192008', 'regions': [{'start': 0, 'hex': '000000020000005c00000040000000000132000000000018'}, {'start': 14940, 'hex': '1711002b000000020000002b00000002160b00040000004c000000001632052b000000780000000100000001000500000000000100150000ffffff1841192007411920084119200900050000000000024120140a0000000104010a2b000000000901202b0000000000000000000b000000000000000e0000'}, {'start': 14892, 'hex': '08061c2c00000230000000220000002c000002340000002208051c1c0000002bc2a40000411906090000001c00000001'}]}
OFFSET=M['rate_offset']; ORIGINAL=120
ANCHOR=bytes.fromhex(M['anchor_hex']); ANCHOR_OFFSET=M['anchor_offset']
RATES=(50,100,200,300,500)
REGIONS=[(r['start'],bytes.fromhex(r['hex'])) for r in M['regions']]

def rate_word(percent):
    if type(percent) is not int or not 1<=percent<=500:raise Reject('Enter a whole healing rate from 1 to 500 percent')
    if percent==100:return ORIGINAL
    return ORIGINAL*percent//100

def matches(read,base,expected=ORIGINAL):
    if not valid(base,M['seq_size']):return False
    for off,raw in REGIONS:
        goal=bytearray(raw)
        if off<=OFFSET<=off+len(raw)-4:struct.pack_into('>I',goal,OFFSET-off,expected)
        actual=read(base+off,len(raw))
        if actual!=bytes(goal):
            # Other TvC SEQ headers have a runtime-populated fourth word.
            # Permit only that one specific relocation, and still require all
            # other header bytes and both independent code blocks to match.
            if not (off==0 and actual is not None and len(actual)==len(goal)
                    and actual[:12]==goal[:12] and actual[16:]==goal[16:]
                    and 0x80000000<=struct.unpack_from('>I',actual,12)[0]<0x81800000
                    and struct.unpack_from('>I',actual,12)[0]%4==0):return False
    return True

def scan(read,ranges=((0x90000000,0x94000000),(0x80004000,0x81800000)),chunk=0x10000,diagnostic=None):
    anchors=[(ANCHOR_OFFSET,ANCHOR), (REGIONS[2][0],REGIONS[2][1][:32]), (REGIONS[1][0],REGIONS[1][1][:32])]
    raw_hits=[0]*len(anchors); rejected=set(); report_count=0
    overlap=max(len(v) for _,v in anchors)-1
    seen=set();total=sum(b-a for a,b in ranges);done=0;miss=0
    for start,end in ranges:
        tail=b''
        for addr in range(start,end,chunk):
            n=min(chunk,end-addr)
            try:b=read(addr,n)
            except Exception:b=None
            if b is None or len(b)!=n:tail=b'';miss+=1
            else:
                buf=tail+bytes(b)
                for i,(offset,anchor) in enumerate(anchors):
                    pos=0
                    while True:
                        hit=buf.find(anchor,pos)
                        if hit<0:break
                        pos=hit+1
                        if hit+len(anchor)<=len(tail):continue
                        raw_hits[i]+=1;base=addr-len(tail)+hit-offset
                        if base in seen:continue
                        if matches(read,base):seen.add(base);yield 'found',base
                        elif diagnostic and base not in rejected and report_count<16:
                            rejected.add(base);report_count+=1;regions=[]
                            for off,raw in REGIONS:
                                if not valid(base+off,len(raw)):continue
                                try:actual=read(base+off,len(raw))
                                except Exception:actual=None
                                regions.append({'offset':hex(off),'expected':raw.hex(),'actual':bytes(actual).hex() if actual else None})
                            diagnostic('heal_scan_candidate_rejected',base=hex(base),anchor=i,regions=regions)
                tail=buf[-overlap:]
            done+=n;yield 'progress',done/total
    if diagnostic:diagnostic('heal_scan_signature_counts',raw_hits=raw_hits,verified=len(seen),unread_chunks=miss)
    yield 'done',miss

class HealSelector:
    def __init__(self,read,write,emit):
        self.read,self.write,self.emit=read,write,emit
        self.base=None;self.current=ORIGINAL;self.context=None;self.locked=False
        self.pending=None;self.scanner=None;self.hits=[];self.status='Native rate • 100%';self.rate=100
    @staticmethod
    def identity(s):
        return (s['director'],s['mode'],tuple(sorted((a['slot'],a['base'],a['character_id']) for a in s['actors'])))
    def guard(self,s,idle=True):
        if not s or self.identity(s)!=self.context:raise Reject('Battle or fighters changed')
        r=self.read;d=int(s['director'],16)
        if not valid(d,64) or r(0x80000000,6)!=b'STKE08' or word(r,DIRECTOR)!=d or word(r,MODE)!=s['mode'] or word(r,d+12)!=4:raise Reject('Battle changed')
        rolls=[a for a in s['actors'] if a['character_id']==19]
        if not rolls:raise Reject('No live Roll')
        for a in rolls:
            p=int(a['base'],16);i=SLOTS.index(a['slot'])
            if not valid(p,0x4664) or word(r,ROOT+8*i)!=p or word(r,p+4)!=i or word(r,p+0x14)!=19:raise Reject('Roll identity changed')
            if idle and word(r,p+0x44a0)==1 and word(r,p+0x1e8)!=1:raise Reject('Waiting for Roll to stand idle')
        return True
    def prepare(self,s):
        """Read-only discovery before the user requests a modified rate."""
        if self.locked or not s:return
        ident=self.identity(s)
        if self.context!=ident:
            if self.current!=ORIGINAL:self.invalidate('Battle changed');return
            self.cancel_scan();self.base=None;self.context=ident
        self.guard(s,idle=False)
        if self.base is None and self.scanner is None:
            self.scanner=scan(self.read,diagnostic=self.emit);self.hits=[]
            self.status='Finding Roll effect script…'
            self.emit('heal_rate_prepare')
    def readiness(self):
        if self.locked:return 'BLOCKED — restart game; script state uncertain'
        if self.scanner is not None:return 'SCANNING — do not perform test super yet'
        if self.pending is not None:return f'QUEUED {self.pending}% — stand idle; do not super yet'
        if self.base is None:return 'NOT READY — script not located; retry rate selection'
        return f'READY — {self.rate}% effect operand verified; '+('choose a rate or test baseline' if self.rate==100 else 'perform healing super now')
    def request(self,s,percent):
        rate_word(percent)
        if self.locked:raise Reject('Script write uncertain; restart Dolphin')
        if not s:raise Reject('Waiting for live Roll sample')
        ident=self.identity(s)
        if self.context!=ident:
            if self.current!=ORIGINAL:self.invalidate('Battle changed');raise Reject(self.status)
            self.base=None;self.context=ident;self.scanner=None
        self.guard(s,idle=False)
        self.pending=percent
        self.emit('heal_rate_requested',percent=percent)
        if percent==100 and self.current==ORIGINAL:
            self.cancel_scan();self.status='Native rate • 100%';return
        if self.base is None and self.scanner is None:
            self.scanner=scan(self.read,diagnostic=self.emit);self.hits=[];self.status='Finding Roll effect script…'
        else:self.status='Queued • next standing idle'
    def cancel_scan(self):self.pending=None;self.scanner=None;self.hits=[]
    def invalidate(self,reason):
        self.cancel_scan();self.base=None;self.context=None
        if self.current!=ORIGINAL or self.locked:
            self.locked=True;self.status='Modified script may be unloaded; restart game before further healing writes'
        else:self.status='Native rate • '+reason
        self.emit('heal_rate_context_lost',reason=reason,modified=self.current!=ORIGINAL)
    def apply(self,s,percent):
        if self.locked or self.base is None:raise Reject('Locate a unique native script first')
        self.guard(s);goal=rate_word(percent)
        if not matches(self.read,self.base,self.current):
            self.locked=True;raise Reject('Script changed; restart game')
        self.guard(s)
        if goal!=self.current:
            addr=self.base+OFFSET
            if word(self.read,addr)!=self.current:raise Reject('Operand changed before write')
            self.locked=True
            self.emit('heal_rate_write_attempt',address=hex(addr),old=hex(self.current),new=hex(goal),percent=percent)
            if not self.write(addr,goal) or not matches(self.read,self.base,goal):raise Reject('Script write uncertain; restart game')
            self.current=goal;self.locked=False
        self.rate=percent;self.pending=None
        self.status=f'{percent}% rate effect operand verified • next heal' if percent!=100 else 'Native rate restored • 100%'
        self.emit('heal_rate_applied',percent=percent,address=hex(self.base+OFFSET),host_monotonic_ns=time.monotonic_ns())
    def tick(self,s):
        if self.locked:return
        if self.context is not None and self.identity(s)!=self.context:
            self.invalidate('Battle changed');return
        if self.pending is None and self.scanner is None:return
        try:
            self.guard(s,idle=False)
            if self.scanner is not None:
                # Incremental scan on the existing GUI loop; no second Dolphin thread.
                until=time.monotonic()+.006
                for _ in range(8):
                    event,val=next(self.scanner)
                    if event=='found':self.hits.append(val)
                    elif event=='progress':self.status=f'Finding Roll effect script… {val:.0%}'
                    elif event=='done':
                        self.scanner=None;self.emit('heal_rate_scan',hits=[hex(x) for x in self.hits],unread_chunks=val)
                        if len(self.hits)!=1 or val:
                            count=len(self.hits);self.cancel_scan();self.status=f'Scan blocked: {count} matches, {val} unread chunks';return
                        self.base=self.hits[0];self.status='Native effect script located • choose healing rate';break
                    if time.monotonic()>until:break
                if self.scanner is not None:return
            if self.pending is not None:self.apply(s,self.pending)
        except Reject as e:
            self.status=str(e)
            if self.locked:self.cancel_scan()
        except Exception as e:
            self.cancel_scan();self.status=f'Rate experiment stopped: {e}'
    def stop(self,s,immediate=False):
        self.cancel_scan()
        if self.current==ORIGINAL and not self.locked:self.status='Native rate • 100%';return True
        if self.locked or not s:self.status='Restoration unverified; restart game';return False
        try:
            if immediate:self.apply(s,100)
            else:self.request(s,100)
            return self.current==ORIGINAL
        except Exception as e:self.status=f'Restore blocked: {e}; restart game if closing';return False
