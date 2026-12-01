"""Experimental STKE08 indirect native HUD. Fresh boot for install; no Gecko."""
import argparse, struct, time
from pathlib import Path
from tvcgui.platform.dolphin import hook,rbytes,wbytes
BASE=0x800023c8; MARK=BASE+84; DRAW=0x80002c1c
SLOTS=((0x803bb3a4,0x80322b8c,BASE),(0x803bb3a8,0x803249e4,DRAW))
PAYLOAD=(Path(__file__).resolve().parent/'v12_payload.bin').read_bytes()
def pack(v): return struct.pack('>I',v)
def read(a,n):
 b=bytes(rbytes(a,n))
 if len(b)!=n: raise RuntimeError('Short read')
 return b
def u(a): return struct.unpack('>I',read(a,4))[0]
def put(a,b):
 b=bytes(b)
 wbytes(a,b)
 if read(a,len(b))!=b: raise RuntimeError(f'Write verification failed: {a:08X}')
def owned(): return read(MARK,8)==b'TVCCNT12' and all(u(s)==v for s,o,v in SLOTS)
def status():
 print(f'Installed={owned()} state={u(MARK+24)} phase={u(MARK+68)} pane={u(MARK+476):08X} attempts={u(MARK+468)} returns={u(MARK+472)} enabled={u(MARK+480)}')
def main():
 p=argparse.ArgumentParser(description=__doc__); p.add_argument('action',choices=['install','status','hide','restore']); p.add_argument('--p1',default='Player One'); p.add_argument('--p2',default='Player Two'); p.add_argument('--score1',type=int,default=0); p.add_argument('--score2',type=int,default=0); p.add_argument('--ft',type=int,default=3); p.add_argument('--next1',default='Player Three'); p.add_argument('--next2',default='Player Four'); p.add_argument('--outline',type=float,default=2.5); a=p.parse_args()
 if not 1<=a.ft<=99 or not 0<=a.score1<=a.ft or not 0<=a.score2<=a.ft or a.score1==a.score2==a.ft or not 0<=a.outline<=8: p.error('Invalid scores or outline')
 hook()
 if read(0x80000000,6)!=b'STKE08': raise SystemExit('Wrong game')
 if a.action=='install':
  if owned(): raise SystemExit('Already installed; fresh boot for a different test layout')
  if any(u(s)!=o or u(o)!=0x9421ffe0 for s,o,v in SLOTS): raise SystemExit('Unexpected hook; fresh boot with native Gecko disabled')
  if read(BASE,len(PAYLOAD))!=bytes(len(PAYLOAD)): raise SystemExit('Scratch occupied; no writes')
  rows=[(f'{a.p1} {a.score1} - {a.score2} {a.p2}',-320,65,26),(f'FIRST TO {a.ft}' if max(a.score1,a.score2)<a.ft else f'{a.p1 if a.score1==a.ft else a.p2} WINS',-100,-80,30),(f'UP NEXT: {a.next1} vs {a.next2}',-300,-240,24)]
  blob=bytearray(PAYLOAD)
  for i,(text,x,y,size) in enumerate(rows):
   b=text.encode('utf-16-be'); n=len(b)//2
   if n>63 or '\0' in text: p.error('Maximum 63 UTF-16 units per line')
   off=84+840+i*160; blob[off:off+160]=struct.pack('>Ifff4sfII',1,x,y,size,b'\xff'*4,a.outline,n,0)+b.ljust(128,b'\0')
  struct.pack_into('>I',blob,84+480,1)
  put(BASE,blob)
  if any(u(s)!=o for s,o,v in SLOTS): raise SystemExit('Slot changed; no activation')
  for s,o,v in SLOTS: put(s,pack(v))
  print('Installed live; waiting for timer pane')
  for _ in range(10): status(); time.sleep(1)
 elif not owned(): raise SystemExit('V12 not installed')
 elif a.action=='status': status()
 elif a.action=='hide': put(MARK+480,pack(0)); status()
 elif a.action=='restore':
  put(MARK+480,pack(0))
  for s,o,v in reversed(SLOTS):
   if u(s)==v: put(s,pack(o))
  print('Pointers restored; scratch retained until reboot')
if __name__=='__main__': main()
