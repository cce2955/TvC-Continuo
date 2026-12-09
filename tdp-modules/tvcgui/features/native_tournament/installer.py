import struct
import hashlib
import time
from pathlib import Path
from . import fonts
from .native_tournament_v12 import hook, read, owned, put, pack, u, MARK, BASE, PAYLOAD, SLOTS



def update(rows, previous=None):
    if len(rows) != 8: raise ValueError("Expected eight native slots")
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
                    put(MARK+0xde4+i*160+16, new[4])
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
    put(MARK+0xde4, blob)
    put(MARK+480, pack(1))


def update_live(rows):
    if not owned() or not u(MARK+480): return
    for i, (_,x,y,size,color,outline) in enumerate(rows):
        a=MARK+0xde4+i*160
        for off, value in ((4,struct.pack('>f',x)),(8,struct.pack('>f',y)),(12,struct.pack('>f',size)),(16,color),(20,struct.pack('>f',outline))):
            put(a+off,value)

def hide():
    """Disable drawing, retaining the verified hooks/font for the next popup."""
    if owned() and u(MARK+480):
        put(MARK+480, pack(0))


def font_matches(font_key):
    target = fonts.resource(fonts.resolve(font_key))
    return read(0x90A92620, len(target)) == target


def health():
    # One bounded read of the renderer-owned diagnostics, never guest writes.
    if not owned():
        return None
    b = read(MARK, 484)
    return {name: struct.unpack_from('>I', b, off)[0] for name, off in
            (('calls',8), ('state',24), ('phase',68), ('attempts',468),
             ('returns',472), ('pane',476), ('enabled',480))}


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
    original=(root/'tvc_font_original.bin').read_bytes()
    addr=0x90A92620
    replacement=read(addr,len(original))
    if replacement!=original and fonts.known(replacement):
        # Restore maps before glyphs; do not touch unknown font resources.
        _replace_font(replacement, original, reverse=True)
    # Retain scratch to avoid racing a previously dispatched callback.

def reusable():
    return (read(MARK,8)==b'TVCCNT13' and read(BASE,84)==PAYLOAD[:84]
            and read(BASE+0x854,2964-0x854)==PAYLOAD[0x854:2964]
            and not u(MARK+480))

def _replace_font(current, target, *, reverse=False, require_owned=False):
    addr=0x90A92620
    if len(current)!=58236 or len(target)!=len(current): raise ValueError('Invalid native font length')
    expected=bytearray(current)
    spans=[(0,0xe060),(0xe060,0xe1b4),(0xe1b4,len(current))]
    if reverse: spans.reverse()
    def check_game():
        if read(0x80000000,6)!=b'STKE08' or (require_owned and not owned()):
            raise RuntimeError('Game or renderer ownership changed; font writes stopped.')
    try:
        for lo,hi in spans:
            changed=[i for i in range(lo,hi) if current[i]!=target[i]]
            if not changed: continue
            first,last=changed[0],changed[-1]+1
            check_game()
            if read(addr,len(current))!=expected: raise RuntimeError('Font changed before write.')
            put(addr+first,target[first:last])
            expected[first:last]=target[first:last]
        if read(addr,len(target))!=target: raise RuntimeError('Native font verification failed.')
    except Exception:
        # Roll back only an exact image produced by this transaction; never
        # overwrite unknown bytes or a changed game/renderer. HUD stays hidden.
        try:
            check_game()
            if expected!=current and read(addr,len(current))==expected:
                for lo,hi in reversed(spans):
                    if expected[lo:hi]!=current[lo:hi]:
                        check_game()
                        if read(addr,len(current))!=expected: break
                        put(addr+lo,current[lo:hi]); expected[lo:hi]=current[lo:hi]
        except Exception:
            pass
        raise

def ensure_installed(font_key=fonts.DEFAULT_FONT):
    if read(0x80000000, 6) != b'STKE08':
        raise RuntimeError('Wrong game; no writes performed.')
    root = Path(__file__).resolve().parent
    already = owned()
    if not already:
        if not reusable() and read(MARK+0xde4,1280)!=bytes(1280):
            raise RuntimeError("Expanded text scratch occupied; no writes performed.")
        if any(u(s) != o or u(o) != 0x9421ffe0 for s,o,v in SLOTS):
            raise RuntimeError('Unexpected hook; fresh boot with native Gecko disabled.')
        if read(BASE, len(PAYLOAD)) != bytes(len(PAYLOAD)) and not reusable():
            raise RuntimeError('Scratch occupied; fresh boot required.')
    original = (root / 'tvc_font_original.bin').read_bytes()
    replacement = fonts.resource(fonts.resolve(font_key))
    addr = 0x90A92620
    print('Waiting for known font resource (enter a match if necessary)...', flush=True)
    deadline = time.monotonic() + 0
    while True:
        if read(0x80000000, 6) != b'STKE08':
            raise RuntimeError('Game changed.')
        current = read(addr, len(original))
        if current in (original, replacement) or fonts.known(current) or hashlib.sha256(current).hexdigest() in ('af61832eeef72c9554a0c089cba73840731fb855ee632820ed1731e215885ee4', '6cae8a015ab6e1e10cbd1c7487d1573d2e508cc2716784827056ead06bb18c41'):
            break
        if time.monotonic() >= deadline:
            raise RuntimeError('Known font not found; no font writes performed.')
        time.sleep(.05)
    if current != replacement:
        if already:
            put(MARK+480, pack(0))
            for _ in range(30):
                before = (u(MARK+468), u(MARK+472))
                time.sleep(.1)
                if before[0] == before[1] and before == (u(MARK+468), u(MARK+472)):
                    break
            else:
                raise RuntimeError('Renderer did not settle; HUD hidden.')
        if read(addr, len(original)) != current:
            raise RuntimeError('Font changed before installation; no writes.')
        _replace_font(current,replacement,require_owned=already)
        print('Native font installed live and verified.', flush=True)
    else:
        print('Native font already installed.')
    if owned():
        # The stock init hook latches 255 only when the font magic is absent.
        # Retry that specific terminal failure after exact font verification;
        # never reset a partially constructed TextBox or ResFont.
        if u(MARK+24) == 255 and u(MARK+68) == 0:
            hide()
            if owned() and u(MARK+24) == 255 and u(MARK+68) == 0 and font_matches(font_key):
                put(MARK+24, pack(0))
        print('Reusing V12 renderer.')
        return
    if any(u(s) != o or u(o) != 0x9421ffe0 for s,o,v in SLOTS) or (read(BASE,len(PAYLOAD)) != bytes(len(PAYLOAD)) and not reusable()):
        raise RuntimeError('Renderer preconditions changed; no activation.')
    blob = bytearray(PAYLOAD)
    struct.pack_into('>I', blob, 84+480, 0)
    if not reusable() and read(MARK+0xde4,1280)!=bytes(1280):
        raise RuntimeError("Expanded text scratch changed; no activation.")
    put(MARK+0xde4,bytes(1280))
    put(BASE, blob)
    if any(u(s) != o for s,o,v in SLOTS):
        raise RuntimeError('Slot changed; no activation.')
    for s,o,v in SLOTS:
        put(s, pack(v))
    if not owned():
        raise RuntimeError('Renderer verification failed.')
    print('V12 renderer installed live.')

