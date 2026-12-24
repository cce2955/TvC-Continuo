"""Experimental STKE08 observer; fixed descriptor base validated in R3–R7."""
import struct
from .music_catalog import RESOURCES
ANCHOR=0x91553010
KEYS={ANCHOR+(r.dsp_entry-6)*0x90:r.key for r in RESOURCES if r.key.startswith('s_bgm_')}
KEYS.update({ANCHOR+(i+23)*0x90:f'stage_{i:02d}' for i in range(1,15)})
KEYS[0x91554570]='stage_17'
def observe(io):
    try:
        if bytes(io.rbytes(0x80000000,6))!=b'STKE08': return None
        b=io.rbytes(0x8042C420,96*0x800)
        if len(b)!=96*0x800: return None
        pointers={struct.unpack_from('>I',b,i+0x1c)[0] for i in range(0,len(b),0x800) if struct.unpack_from('>I',b,i+0x14)[0]==0xff010064 and struct.unpack_from('>I',b,i+0x5c)[0]}
        if len(pointers)==1: return KEYS.get(next(iter(pointers)))
    except Exception: pass
    return None
