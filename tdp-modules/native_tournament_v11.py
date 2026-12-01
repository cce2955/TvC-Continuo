"""Standalone tournament HUD test. Pause Dolphin before applying changes."""
import argparse, struct, json
from pathlib import Path
from tvcgui.platform.dolphin import hook,rbytes,wbytes
P=argparse.ArgumentParser(); P.add_argument('action',choices=['show','apply','hide','status']); P.add_argument('--p1',default='Player One'); P.add_argument('--p2',default='Player Two'); P.add_argument('--score1',type=int,default=0); P.add_argument('--score2',type=int,default=0); P.add_argument('--ft',type=int,default=3); P.add_argument('--next1',default=''); P.add_argument('--next2',default=''); P.add_argument('--outline',type=float,default=2.5); P.add_argument('--layout',type=Path); a=P.parse_args()
if not 1<=a.ft<=99 or not 0<=a.score1<=a.ft or not 0<=a.score2<=a.ft or (a.score1==a.score2==a.ft) or not 0<=a.outline<=8: P.error('Invalid score, format or outline')
def slot(text,x,y,size=26,color='FFFFFFFF'):
 b=text.encode('utf-16-be'); n=len(b)//2
 if n>63 or '\0' in text: raise ValueError('Maximum 63 UTF-16 units per slot')
 c=bytes.fromhex(color); assert len(c)==4
 return struct.pack('>Ifff4sfII',1,x,y,size,c,a.outline,n,0)+b.ljust(128,b'\0')
rows=[(a.p1,-420,65,26),(a.p2,135,65,26),(str(a.score1),-100,65,32),(str(a.score2),75,65,32),(f'FIRST TO {a.ft}',-65,-45,22)]
if a.next1 or a.next2: rows.append((f'UP NEXT: {a.next1} vs {a.next2}',-300,-240,24))
if max(a.score1,a.score2)==a.ft: rows.append((f'{a.p1 if a.score1==a.ft else a.p2} WINS {a.score1}-{a.score2}',-220,-100,36))
if a.layout: rows=json.loads(a.layout.read_text(encoding='utf-8'))
if len(rows)>16: P.error('Maximum 16 slots')
blob=b''.join(slot(*r) for r in rows).ljust(2560,b'\0')
hook()
def u(x): return struct.unpack('>I',rbytes(x,4))[0]
def put(x,b):
 wbytes(x,b)
 if bytes(rbytes(x,len(b)))!=b: raise RuntimeError(f'Write verification failed at {x:08X}')
h=0x80322b8c; w=u(h)
if w>>26!=18: raise SystemExit('Hook not installed')
d=w&0x03fffffc
if d&0x02000000: d-=0x04000000
m=((0 if w&2 else h)+d+84)&0xffffffff
if bytes(rbytes(m,8))!=b'TVCCNT11': raise SystemExit('V11 marker not found')
print(f'Marker={m:08X} state={u(m+24)} phase={u(m+68)} timer={u(m+476):08X} attempts={u(m+468)} returns={u(m+472)} enabled={u(m+480)}')
if a.action=='status': raise SystemExit(0)
if a.action!='hide' and (u(m+24)!=5 or u(m+68)!=4 or not u(m+476)): raise SystemExit('Not ready: enter active match')
if input('Pause Dolphin emulation now; type PAUSED: ')!='PAUSED': raise SystemExit('Cancelled')
if bytes(rbytes(m,8))!=b'TVCCNT11': raise SystemExit('Marker changed')
put(m+480,b'\0'*4)
if a.action!='hide':
 put(m+840,blob); put(m+480,struct.pack('>I',1))
print('Verified; resume Dolphin')
