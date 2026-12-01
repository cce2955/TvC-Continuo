import argparse, struct, math, time
from tvcgui.platform.dolphin import hook,rbytes,wbytes
p=argparse.ArgumentParser()
p.add_argument('--text'); p.add_argument('--x',type=float); p.add_argument('--y',type=float)
p.add_argument('--size',type=float); p.add_argument('--width',type=float); p.add_argument('--height',type=float)
p.add_argument('--box-width',type=float); p.add_argument('--box-height',type=float)
p.add_argument('--color'); p.add_argument('--opacity',type=int)
g=p.add_mutually_exclusive_group(); g.add_argument('--enable',action='store_true'); g.add_argument('--disable',action='store_true')
a=p.parse_args()
for k in ('x','y','size','width','height','box_width','box_height'):
 v=getattr(a,k)
 if v is not None and (not math.isfinite(v) or abs(v)>10000 or (k not in ('x','y') and v<=0)): p.error('Invalid '+k)
if a.opacity is not None and not 0<=a.opacity<=255: p.error('Opacity must be 0–255')
color=None
if a.color is not None:
 try: color=bytes.fromhex(a.color.lstrip('#')); assert len(color)==4
 except (ValueError,AssertionError): p.error('Color must be RRGGBBAA')
s=None
if a.text is not None:
 s=a.text.encode('utf-16-be'); n=len(s)//2
 if n>127 or '\0' in a.text: p.error('Maximum 127 UTF-16 units, no embedded NUL')
hook()
def u(addr): return struct.unpack('>I',rbytes(addr,4))[0]
def put(addr,b):
 wbytes(addr,b)
 if rbytes(addr,len(b))!=b: raise SystemExit(f'Write verification failed at {addr:08X}; rendering left disabled')
def word(addr,v): put(addr,struct.pack('>I',v))
def flt(addr,v): put(addr,struct.pack('>f',v))
h=0x80322b8c; w=u(h)
if w>>26!=18: raise SystemExit('Hook not installed')
d=w&0x03fffffc
if d&0x02000000: d-=0x04000000
m=((0 if w&2 else h)+d+84)&0xffffffff
if rbytes(m,8)!=b'TVCCNT09': raise SystemExit('V9 marker not found')
o=m+72; state=u(m+24); phase=u(m+68); enabled=u(m+480)
changes=any(v is not None for v in (s,a.x,a.y,a.size,a.width,a.height,a.box_width,a.box_height,color,a.opacity))
if a.disable or changes: word(m+480,0)
if changes or a.enable:
 if state!=5 or phase!=4 or u(o)!=0x803bb408 or u(o+216)!=m+584: raise SystemExit('Not ready: enter active match')
 if changes:
  time.sleep(.1)
  if s is not None:
   put(m+584,s.ljust(256,b'\0')); put(o+254,struct.pack('>H',n))
  for addr,v in [(m+576,a.x),(m+580,a.y),(o+232,a.width if a.width is not None else a.size),(o+236,a.height if a.height is not None else a.size),(o+108,a.box_width),(o+112,a.box_height)]:
   if v is not None: flt(addr,v)
  if color is not None: put(o+220,color*2)
  if a.opacity is not None: put(o+184,bytes([a.opacity,a.opacity]))
 if not a.disable and (a.enable or enabled):
  if not u(m+476): raise SystemExit('Timer pane not observed yet')
  word(m+480,1)
print(f'Marker={m:08X}; calls={u(m+8)}; state={state}; phase={phase}')
print(f'Draw attempts={u(m+468)}; returns={u(m+472)}; timer={u(m+476):08X}; enabled={u(m+480)}')
print('Text:',rbytes(m+584,256).decode('utf-16-be',errors='replace').split('\0')[0])
print('X/Y:',struct.unpack('>ff',rbytes(m+576,8)))
print('Font width/height:',struct.unpack('>ff',rbytes(o+232,8)))
print('Box width/height:',struct.unpack('>ff',rbytes(o+108,8)))
