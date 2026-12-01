"""STKE08 indirect layout traversal probe. Restore native_indirect_probe first."""
import argparse, struct, time, csv
from tvcgui.platform.dolphin import hook, rbytes, wbytes
BASE=0x800023C8
TABLES=[0x803BB2C8,0x803BB390,0x803BB408,0x803BB4CC,0x803BB558]
ORIGINAL=0x80322B8C
STRIDE=64

def pack(*v): return struct.pack('>'+ 'I'*len(v),*v)
def read(a,n):
 b=rbytes(a,n)
 if len(b)!=n: raise RuntimeError('Short read')
 return b
def put(a,b):
 if not wbytes(a,b) or read(a,len(b))!=b: raise RuntimeError(f'Write failed {a:08X}')
def payload(i):
 a=BASE+i*STRIDE; c=a+48
 words=[0x9421FFF0,0x91610008,0x9181000C,0x3D808000,0x618C0000|(c&0xffff),0x816C0000,0x396B0001,0x916C0000,0x8181000C,0x81610008,0x38210010,0x48000000|((ORIGINAL-(a+44))&0x03fffffc),0,0x4C494631,0,0]
 return pack(*words)
def owned(i):
 b=read(BASE+i*STRIDE,STRIDE); p=payload(i)
 return b[:48]==p[:48] and b[52:]==p[52:]
def main():
 p=argparse.ArgumentParser(description=__doc__); p.add_argument('action',choices=['install','watch','restore']); p.add_argument('--seconds',type=float,default=60); args=p.parse_args(); hook()
 if read(0x80000000,6)!=b'STKE08': raise SystemExit('Wrong game')
 if read(ORIGINAL,4)!=pack(0x9421FFE0) or read(0x803BB3A8,4)!=pack(0x803249E4): raise SystemExit('Restore previous probes or fresh boot first')
 slots=[t+20 for t in TABLES]
 if args.action=='install':
  for i,s in enumerate(slots):
   if read(s,4)!=pack(ORIGINAL) or read(BASE+i*STRIDE,STRIDE)!=bytes(STRIDE): raise SystemExit('Occupied slot or scratch; fresh boot required')
  for i in range(5): put(BASE+i*STRIDE,payload(i))
  for i,s in enumerate(slots): put(s,pack(BASE+i*STRIDE))
 elif args.action=='restore':
  for i,s in enumerate(slots):
   if owned(i) and read(s,4)==pack(BASE+i*STRIDE): put(s,pack(ORIGINAL))
  print('Owned pointers restored; payload retained until reboot'); return
 for i,s in enumerate(slots):
  if not owned(i) or read(s,4)!=pack(BASE+i*STRIDE): raise SystemExit('Probe not installed')
 start=time.monotonic(); prev=None
 with open('native_lifecycle_trace.csv','w',newline='') as f:
  w=csv.writer(f); w.writerow(['seconds','pane','picture','textbox','window','bounding'])
  while time.monotonic()-start<args.seconds:
   counts=[struct.unpack('>I',read(BASE+i*STRIDE+48,4))[0] for i in range(5)]
   delta=[(x-y)&0xffffffff for x,y in zip(counts,prev)] if prev is not None else [0]*5; prev=counts
   t=round(time.monotonic()-start,2); w.writerow([t,*delta]); f.flush(); print(f'{t:6.2f}s pane={delta[0]} picture={delta[1]} textbox={delta[2]} window={delta[3]} bounding={delta[4]}',flush=True); time.sleep(.25)
if __name__=='__main__': main()
