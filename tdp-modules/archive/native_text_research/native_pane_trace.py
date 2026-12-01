"""Read-only Gecko pane trace. Run from tdp-modules with Dolphin paused."""
import struct
from tvcgui.platform.dolphin import hook, rbytes

def main():
    hook()
    print('Hook:', rbytes(0x80322B8C,4).hex())
    marker=b'TVCPANE2'
    found=False
    for a in range(0x80000000,0x81800000,0x100000):
        data=rbytes(a,min(0x100007,0x81800000-a))
        p=data.find(marker)
        while 0<=p<0x100000:
            raw=rbytes(a+p,40)
            if len(raw)==40:
                count,ptr,vt,n1,n2,n3,matches,matchptr=struct.unpack('>8I',raw[8:])
                print(f'Marker: {a+p:08X}; calls={count}; last pane={ptr:08X}; vtable={vt:08X}')
                print('Last name:',repr(raw[20:32].split(b'\0')[0]))
                print(f'Time_wak matches={matches}; matching pointer={matchptr:08X}')
                found=True
            p=data.find(marker,p+1)
    if not found: print('Trace marker not found')
if __name__=='__main__': main()
