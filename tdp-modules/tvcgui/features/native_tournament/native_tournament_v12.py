"""Experimental STKE08 indirect native HUD. Fresh boot for install; no Gecko."""
import argparse, struct, time
from pathlib import Path
from tvcgui.platform.dolphin import hook,rbytes,wbytes
BASE=0x800023c8; MARK=BASE+84; DRAW=0x80002c1c
SLOTS=((0x803bb3a4,0x80322b8c,BASE),(0x803bb3a8,0x803249e4,DRAW))
PAYLOAD=(Path(__file__).resolve().parent/'v12_payload.bin').read_bytes()
def pack(v): return struct.pack('>I',v)
def read(a,n):
 b=bytes(rbytes(a,n))
 if len(b)!=n: raise RuntimeError('Short read')
 return b
def u(a): return struct.unpack('>I',read(a,4))[0]
def put(a,b):
 b=bytes(b)
 wbytes(a,b)
 if read(a,len(b))!=b: raise RuntimeError(f'Write verification failed: {a:08X}')
def owned(): return read(MARK,8)==b'TVCCNT13' and all(u(s)==v for s,o,v in SLOTS)
def status():
 print(f'Installed={owned()} state={u(MARK+24)} phase={u(MARK+68)} pane={u(MARK+476):08X} attempts={u(MARK+468)} returns={u(MARK+472)} enabled={u(MARK+480)}')
# Standalone V12 CLI is intentionally disabled for the expanded renderer.
# The integrated installer validates both scratch regions before activation.
