"""Experimental STKE08 direct code injection; no JIT invalidation performed."""
import argparse, struct, time
from tvcgui.platform.dolphin import hook, rbytes, wbytes
H=0x80322B8C; B=0x800023C8; ORIGINAL=0x9421FFE0
WORDS=[0x9421FFE0,0x90010008,0x9081000C,0x90A10014,0x7C0802A6,0x90010010,0x48000011,0x54564343,0x4E543033,0,0x7C8802A6,0x80A40008,0x38A50001,0x90A40008,0x80010010,0x7C0803A6,0x80A10014,0x8081000C,0x80010008,0x38210020,0x9421FFE0,0]
def branch(src,dst):
 d=dst-src
 if d%4 or not -0x2000000<=d<0x2000000: raise ValueError('branch range')
 return 0x48000000|(d&0x03fffffc)
def pack(*w): return struct.pack('>'+ 'I'*len(w),*w)
WORDS[-1]=branch(B+84,H+4)
PAYLOAD=pack(*WORDS); PATCH=pack(branch(H,B)); COUNTER=B+36

def read(a,n):
 b=rbytes(a,n)
 if len(b)!=n: raise RuntimeError(f'Short read {a:08X}')
 return b
def put(a,b):
 if not wbytes(a,b) or read(a,len(b))!=b: raise RuntimeError(f'Write failed {a:08X}')
def owned():
 b=read(B,len(PAYLOAD)); return b[:36]==PAYLOAD[:36] and b[40:]==PAYLOAD[40:]
def paused():
 if input('Pause Dolphin emulation (not game pause), then type PAUSED: ')!='PAUSED': raise SystemExit('Cancelled')
def status():
 h=read(H,4); print('Hook:',h.hex(), 'direct payload:',owned())
 if owned(): print('Calls:',struct.unpack('>I',read(COUNTER,4))[0])
 return h
p=argparse.ArgumentParser(description=__doc__); p.add_argument('action',choices=['install','status','watch','restore']); a=p.parse_args(); hook()
if read(0x80000000,6)!=b'STKE08': raise SystemExit('Wrong game ID')
if a.action=='install':
 if read(H,4)!=pack(ORIGINAL): raise SystemExit('Original hook not present; disable Gecko and fresh boot')
 if read(B,len(PAYLOAD))!=bytes(len(PAYLOAD)): raise SystemExit('Candidate scratch region occupied; refusing to overwrite')
 put(B,PAYLOAD)
 if read(H,4)!=pack(ORIGINAL): raise SystemExit("Hook changed during installation; refusing to activate payload")
 try: put(H,PATCH)
 except Exception:
  print('Hook write failed; stop and restart Dolphin.'); raise
 print('Installed live. Enter a match if not already in one.'); status()
 for _ in range(5):
  time.sleep(1); status()
elif a.action=='restore':
 paused()
 if read(H,4)!=PATCH or not owned(): raise SystemExit('Not our installed hook; refusing restore')
 put(H,pack(ORIGINAL))
 print('Original instruction restored in RAM. Payload retained because JIT may still reference it. Fully stop/reboot Dolphin before reusing this region.')
elif a.action=='watch':
 for _ in range(10): status(); time.sleep(1)
else: status()
