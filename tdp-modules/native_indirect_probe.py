"""STKE08 experimental data-only virtual dispatch probe. Fresh boot, no native Gecko hooks."""
import argparse, struct, time
from tvcgui.platform.dolphin import hook, rbytes, wbytes
BASE=0x800023C8; SLOT=0x803BB3A8; ORIGINAL=0x803249E4
# Preserve r12 and r11; increment counter, then tail-call original picture draw.
WORDS=[0x9421FFF0,0x91610008,0x9181000C,0x3D808000,0x618C23F8,0x816C0000,0x396B0001,0x916C0000,0x8181000C,0x81610008,0x38210010,0,0,0x494E4431]
WORDS[11]=0x48000000|((ORIGINAL-(BASE+44))&0x03FFFFFC)
def pack(*v): return struct.pack('>'+ 'I'*len(v),*v)
PAYLOAD=pack(*WORDS); COUNTER=BASE+48

def read(a,n):
 b=rbytes(a,n)
 if len(b)!=n: raise RuntimeError('Short read')
 return b

def put(a,b):
 if not wbytes(a,b) or read(a,len(b))!=b: raise RuntimeError(f'Write failed {a:08X}')

def owned():
 b=read(BASE,len(PAYLOAD)); return b[:48]==PAYLOAD[:48] and b[52:]==PAYLOAD[52:]

def status():
 print('Slot:',read(SLOT,4).hex(),'Payload:',owned(),'Calls:',struct.unpack('>I',read(COUNTER,4))[0] if owned() else 'n/a')

def main():
 p=argparse.ArgumentParser(description=__doc__); p.add_argument('action',choices=['install','watch','restore']); a=p.parse_args(); hook()
 if read(0x80000000,6)!=b'STKE08': raise SystemExit('Wrong game')
 if read(0x80322B8C,4)!=pack(0x9421FFE0): raise SystemExit('Previous traversal hook present; fresh boot required')
 if a.action=='install':
  if read(SLOT,4)==pack(BASE) and owned(): print('Already installed')
  else:
   if read(SLOT,4)!=pack(ORIGINAL) or read(BASE,len(PAYLOAD))!=bytes(len(PAYLOAD)): raise SystemExit('Unexpected slot or occupied scratch region')
   put(BASE,PAYLOAD)
   if read(SLOT,4)!=pack(ORIGINAL): raise SystemExit('Slot changed')
   put(SLOT,pack(BASE))
 elif a.action=='restore':
  if not owned() or read(SLOT,4)!=pack(BASE): raise SystemExit('Not our hook')
  put(SLOT,pack(ORIGINAL)); print('Restored data pointer; payload retained until reboot'); return
 for _ in range(10): status(); time.sleep(1)
if __name__=='__main__': main()
