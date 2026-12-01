"""Experimental in-place RFNU patch. Pause emulation before any write."""
import argparse, struct, hashlib
from pathlib import Path
from tvcgui.platform.dolphin import hook,rbytes,wbytes
p=argparse.ArgumentParser(); p.add_argument('action',choices=['status','install','restore']); a=p.parse_args()
root=Path(__file__).resolve().parent
original=(root/'tvc_font_original.bin').read_bytes(); replacement=(root/'tvc_font_v10.bin').read_bytes(); addr=0x90A92620
assert len(original)==len(replacement)==58236
hook()
def read(): return bytes(rbytes(addr,len(original)))
current=read(); state='original' if current==original else 'V10' if current==replacement else 'unknown'
print('Font resource:',hex(addr),state,hashlib.sha256(current).hexdigest()[:16])
if a.action=='status': raise SystemExit(0)
if state=='unknown': raise SystemExit('Resource differs from both known images. No writes performed.')
target=replacement if a.action=='install' else original
if current==target: raise SystemExit('Already in requested state.')
if input('Pause Dolphin emulation now. Type PAUSED to confirm: ')!='PAUSED': raise SystemExit('Cancelled')
if read()!=current: raise SystemExit('Resource changed. No writes performed.')
# Write only differing spans, preserving header and relocated pointers.
spans=[]; i=0
while i<len(target):
 if current[i]==target[i]: i+=1; continue
 start=i
 while i<len(target) and current[i]!=target[i]: i+=1
 spans.append((start,i))
try:
 for start,end in spans: wbytes(addr+start,target[start:end])
 if read()!=target: raise RuntimeError('Verification failed')
except Exception as e:
 print('Write failed:',e,'Attempting rollback; keep Dolphin paused.')
 for start,end in spans: wbytes(addr+start,current[start:end])
 print('Rollback verified:',read()==current); raise
print('Verified',a.action,'; resume Dolphin. If glyphs remain stale, report it; do not reload a save state.')
