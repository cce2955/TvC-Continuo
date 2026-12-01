from tvcgui.platform.dolphin import hook, rbytes
import struct
hook()
a=0x80322B8C
w=struct.unpack('>I',rbytes(a,4))[0]
print(f'Hook: {w:08X}')
if w>>26!=18: raise SystemExit('Hook not installed')
d=w&0x03fffffc
if d&0x02000000: d-=0x04000000
t=((0 if w&2 else a)+d)&0xffffffff
b=rbytes(t,256); i=b.find(b'TVCCNT08')
if i<0: raise SystemExit('V8 marker not found')
m=t+i
calls,pane,vt,name,state,result,fontvt,reserved=struct.unpack('>III4sIIII',rbytes(m+8,32))
print(f'Marker: {m:08X}; calls={calls}; pane={pane:08X}; vtable={vt:08X}; name={name!r}')
print(f'State={state}; assignment result={result:08X}; font vtable={fontvt:08X}')
print('Font words:',rbytes(m+40,28).hex(' '))
print('Resource header:',rbytes(0x90A92620,16).hex())

phase=struct.unpack('>I',rbytes(m+68,4))[0]
obj=m+72
print(f'Text phase={phase}; object={obj:08X}')
print('TextBox vtable:',rbytes(obj,4).hex())
print('TextBox fields:',rbytes(obj+216,44).hex(' '))
print('Text:',rbytes(m+448,20).decode('utf-16-be').rstrip('\0'))

import sys
attempts,returns,source,enabled=struct.unpack('>4I',rbytes(m+468,16))
print(f'Draw attempts={attempts}; returns={returns}; timer pane={source:08X}; enabled={enabled}')
print('Draw hook:',rbytes(0x803249e4,4).hex())
if '--enable' in sys.argv:
    if phase!=4 or state!=5 or not source: raise SystemExit('Not ready: enter active match first')
    from tvcgui.platform.dolphin import wbytes
    wbytes(m+480,struct.pack('>I',1))
    print('Draw enabled')
if '--disable' in sys.argv:
    from tvcgui.platform.dolphin import wbytes
    wbytes(m+480,bytes(4))
    print('Draw disabled')
