from tvcgui.platform.dolphin import hook, rbytes
import struct
hook()
addr=0x80322B8C
word=struct.unpack('>I',rbytes(addr,4))[0]
print(f'Hook: {word:08x}')
if word >> 26 != 18:
    print('Hook not installed')
else:
    disp=word & 0x03fffffc
    if disp & 0x02000000: disp-=0x04000000
    target=((0 if word & 2 else addr)+disp)&0xffffffff
    print(f'Branch target: {target:08X}')
    data=rbytes(target,128)
    for marker in (b'TVCCNT04',b'TVCCNT03'):
        p=data.find(marker)
        if p>=0:
            a=target+p
            print(f'Marker: {a:08X}; version={marker[-2:].decode()}')
            if marker.endswith(b'04'):
                calls,pane,vt,name=struct.unpack('>III4s',rbytes(a+8,16))
                print(f'calls={calls}; pane={pane:08X}; vtable={vt:08X}; name prefix={name!r}')
            else:
                print('calls='+str(struct.unpack('>I',rbytes(a+8,4))[0]))
            break
    else:
        print('Marker not found at active hook target')
        print(data.hex())
