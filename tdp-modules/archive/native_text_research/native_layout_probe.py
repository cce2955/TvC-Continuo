"""Run from the directory containing the tvcgui package: python native_layout_probe.py"""
import struct
import time
import json
from pathlib import Path

OLD=b'Null_00\0'
NEW=b'TVC_001\0'
BASES=(0x921FE860,0x922018A0,0x922052C0,0x92208CE0)
REGIONS=((0x80000000,0x81800000),(0x90000000,0x94000000))

def valid_layout(b):
    return (len(b)==232 and b[:8]==bytes.fromhex('524c5954feff000a')
            and struct.unpack_from('>IHH',b,8)==(232,16,6)
            and b[120:128]==b'pan1\0\0\0L' and b[132:140]==OLD)

def scan(read, needle):
    hits=[]
    for start,end in REGIONS:
        for a in range(start,end,0x100000):
            n=min(0x100000+len(needle)-1,end-a)
            b=read(a,n)
            if len(b)!=n: raise RuntimeError(f'Short read at {a:08X}')
            p=b.find(needle)
            while 0<=p<0x100000:
                hits.append(a+p); p=b.find(needle,p+1)
    return hits

def main():
    from tvcgui.platform.dolphin import hook,rbytes,wbytes
    hook()
    log=[]
    def record(label):
        hits=scan(rbytes,NEW)
        row={'phase':label,'time':time.time(),'hits':[{'address':hex(a),'preceding':rbytes(a-32,32).hex(),'following':rbytes(a+8,32).hex()} for a in hits]}
        log.append(row); Path('native_layout_probe.json').write_text(json.dumps(log,indent=2)); print(label,[hex(a) for a in hits]); return hits
    input('Pause Dolphin in an active match, then press Enter. ')
    if record('baseline'): raise RuntimeError('Marker already exists; use a fresh match.')
    candidates=[a for a in BASES if valid_layout(rbytes(a,232))]
    if not candidates:
        candidates=[a-132 for a in scan(rbytes,OLD) if valid_layout(rbytes(a-132,232))]
    if not candidates: raise RuntimeError('No matching layout found; no writes made.')
    a=candidates[0]; original=rbytes(a,232); addr=a+132
    print(f'Patching one validated layout at {a:08X}, name at {addr:08X}')
    try:
        if not wbytes(addr,NEW) or rbytes(addr,8)!=NEW: raise RuntimeError('Write failed verification')
        record('patched_paused')
        input('Resume Dolphin, restart the match normally, pause again, then press Enter. ')
        record('after_restart')
    finally:
        # Restore only if the complete resource still matches our patched copy.
        expected=original[:132]+NEW+original[140:]
        if rbytes(a,232)==expected:
            print('Resource restored:',bool(wbytes(addr,OLD) and rbytes(addr,8)==OLD))
        else: print('Resource changed or moved; no blind restoration attempted.')
        print('Send native_layout_probe.json. Reload the game to clear any remaining marker.')

if __name__=='__main__': main()
