import struct
import time
from pathlib import Path
from .native_tournament_v12 import hook, read, owned, put, pack, u, MARK, BASE, PAYLOAD, SLOTS



def update(rows, previous=None):
    blob = bytearray()
    for text, x, y, size, color, outline in rows:
        b = text.encode('utf-16-be')
        if len(b) > 126 or '\0' in text:
            raise ValueError('Text exceeds 63 UTF-16 units')
        blob.extend(struct.pack('>Ifff4sfII', bool(text), x, y, size, color, outline, len(b)//2, 0) + b.ljust(128, b'\0'))
    if not owned():
        raise RuntimeError('V12 ownership lost')
    # Color-only changes are aligned RGBA words; no string or layout mutation.
    # The draw hook reads the foreground color with a single lwz.
    if previous is not None and len(previous) == len(rows) and u(MARK+480) == 1:
        if all(old[:4] == new[:4] and old[5:] == new[5:]
               for old, new in zip(previous, rows)):
            for i, (old, new) in enumerate(zip(previous, rows)):
                if old[4] != new[4]:
                    put(MARK+840+i*160+16, new[4])
            return
    put(MARK+480, pack(0))
    for _ in range(30):
        before = (u(MARK+468), u(MARK+472))
        time.sleep(.1)
        if before[0] == before[1] and before == (u(MARK+468), u(MARK+472)):
            break
    else:
        raise RuntimeError('Renderer did not settle; HUD hidden')
    if not owned():
        raise RuntimeError('V12 ownership lost')
    put(MARK+840, blob)
    put(MARK+480, pack(1))


def update_live(rows):
    if not owned() or not u(MARK+480): return
    for i, (_,x,y,size,color,outline) in enumerate(rows):
        a=MARK+840+i*160
        for off, value in ((4,struct.pack('>f',x)),(8,struct.pack('>f',y)),(12,struct.pack('>f',size)),(16,color),(20,struct.pack('>f',outline))):
            put(a+off,value)

def unload():
    if not owned() or read(0x80000000,6)!=b'STKE08': return
    put(MARK+480,pack(0))
    for _ in range(10):
        before=(u(MARK+468),u(MARK+472)); time.sleep(.05)
        if before[0]==before[1] and before==(u(MARK+468),u(MARK+472)): break
    else: raise RuntimeError('HUD hidden; renderer did not settle')
    if not owned(): raise RuntimeError('Ownership changed during unload')
    for s,o,v in reversed(SLOTS):
        if u(s)!=v: raise RuntimeError('Hook changed during unload')
        put(s,pack(o))
    root=Path(__file__).parent
    original=(root/'tvc_font_original.bin').read_bytes(); replacement=(root/'tvc_font_v10.bin').read_bytes()
    addr=0x90A92620
    if read(addr,len(original))==replacement:
        # Restore maps before glyphs; do not touch unknown font resources.
        for lo,hi in ((0xe1b4,len(original)),(0xe060,0xe1b4),(0,0xe060)):
            if original[lo:hi]!=replacement[lo:hi]: put(addr+lo,original[lo:hi])
    # Retain scratch to avoid racing a previously dispatched callback.

def reusable():
    return (read(MARK,8)==b'TVCCNT12' and read(BASE,84)==PAYLOAD[:84]
            and read(BASE+0x854,len(PAYLOAD)-0x854)==PAYLOAD[0x854:]
            and not u(MARK+480))

def ensure_installed():
    if read(0x80000000, 6) != b'STKE08':
        raise RuntimeError('Wrong game; no writes performed.')
    root = Path(__file__).resolve().parent
    already = owned()
    if not already:
        if any(u(s) != o or u(o) != 0x9421ffe0 for s,o,v in SLOTS):
            raise RuntimeError('Unexpected hook; fresh boot with native Gecko disabled.')
        if read(BASE, len(PAYLOAD)) != bytes(len(PAYLOAD)) and not reusable():
            raise RuntimeError('Scratch occupied; fresh boot required.')
    original = (root / 'tvc_font_original.bin').read_bytes()
    replacement = (root / 'tvc_font_v10.bin').read_bytes()
    addr = 0x90A92620
    print('Waiting for known font resource (enter a match if necessary)...', flush=True)
    deadline = time.monotonic() + 0
    while True:
        if read(0x80000000, 6) != b'STKE08':
            raise RuntimeError('Game changed.')
        current = read(addr, len(original))
        if current in (original, replacement):
            break
        if time.monotonic() >= deadline:
            raise RuntimeError('Known font not found; no font writes performed.')
        time.sleep(.05)
    if current == original:
        if already:
            put(MARK+480, pack(0))
            for _ in range(30):
                before = (u(MARK+468), u(MARK+472))
                time.sleep(.1)
                if before[0] == before[1] and before == (u(MARK+468), u(MARK+472)):
                    break
            else:
                raise RuntimeError('Renderer did not settle; HUD hidden.')
        if read(addr, len(original)) != original:
            raise RuntimeError('Font changed before installation; no writes.')
        # Preserve the resource header and pointers. Publish glyph pixels and
        # widths before character maps. This is a live in-place experiment.
        for lo, hi in ((0, 0xe060), (0xe060, 0xe1b4), (0xe1b4, len(original))):
            if original[lo:hi] == replacement[lo:hi]:
                continue
            if read(0x80000000, 6) != b'STKE08' or read(addr+lo, hi-lo) != original[lo:hi]:
                raise RuntimeError('Game or font changed during installation; HUD not activated.')
            # Write only the enclosing changed range, not unchanged headers.
            changed = [i for i in range(lo, hi) if original[i] != replacement[i]]
            first, last = changed[0], changed[-1]+1
            put(addr+first, replacement[first:last])
        if read(addr, len(replacement)) != replacement:
            raise RuntimeError('Font verification failed; HUD not activated.')
        print('V10 font installed live and verified.', flush=True)
    else:
        print('V10 font already installed.')
    if owned():
        print('Reusing V12 renderer.')
        return
    if any(u(s) != o or u(o) != 0x9421ffe0 for s,o,v in SLOTS) or (read(BASE,len(PAYLOAD)) != bytes(len(PAYLOAD)) and not reusable()):
        raise RuntimeError('Renderer preconditions changed; no activation.')
    blob = bytearray(PAYLOAD)
    struct.pack_into('>I', blob, 84+480, 0)
    blob[84+840:84+840+480] = bytes(480)
    put(BASE, blob)
    if any(u(s) != o for s,o,v in SLOTS):
        raise RuntimeError('Slot changed; no activation.')
    for s,o,v in SLOTS:
        put(s, pack(v))
    if not owned():
        raise RuntimeError('Renderer verification failed.')
    print('V12 renderer installed live.')

