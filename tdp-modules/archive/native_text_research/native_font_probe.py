"""Read-only diagnostic; run from tdp-modules with Dolphin paused."""
import struct
from tvcgui.platform.dolphin import hook, rbytes

def main():
    hook()
    print('Hook instruction:',rbytes(0x80322B8C,4).hex())
    print('Font header:',rbytes(0x90A92620,16).hex())
    marker=b'TVCFONT1'
    for start,end in ((0x80000000,0x81800000),(0x90000000,0x94000000)):
        for a in range(start,end,0x100000):
            b=rbytes(a,min(0x100000+7,end-a))
            if len(b)!=min(0x100000+7,end-a): raise RuntimeError(f'Short read {a:08X}')
            p=b.find(marker)
            while 0<=p<0x100000:
                raw=rbytes(a+p,44)
                if len(raw)==44:
                    state,result,*obj=struct.unpack('>9I',raw[8:])
                    print(f'Marker {a+p:08X}: state={state} result={result} object={[hex(x) for x in obj]}')
                p=b.find(marker,p+1)
if __name__=='__main__': main()
