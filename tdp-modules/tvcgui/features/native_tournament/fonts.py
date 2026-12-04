"""Global native font catalogue and bounded RFNU converter.

Only bitmap cells and their three-byte width records can change. All pointers,
CMAP entries, texture geometry and resource length remain those of V10.
"""
from pathlib import Path
from functools import lru_cache
import hashlib
import io
import json
import re
import struct
import threading
from tvcgui.core.paths import user_data_path

ROOT = Path(__file__).resolve().parent
LEGACY = (ROOT / 'tvc_font_v10.bin').read_bytes()
DEFAULT_FONT = 'barlow'
PRESETS = {'barlow': 'Barlow Semi Condensed', 'inter': 'Inter', 'exo2': 'Exo 2',
           'oswald': 'Oswald', 'roboto': 'Roboto', 'legacy': 'Legacy'}
CUSTOM = Path(user_data_path('native_fonts'))
MAX_CUSTOM = 32
MAX_CACHED = 64
MAX_FILE = 16 * 1024 * 1024
GLYPHS = {chr(i): struct.unpack_from('>H', LEGACY, 0xe1c8+2*(i-39))[0] for i in range(39,123)}
GLYPHS.update({chr(c):g for c,g in (struct.unpack_from('>HH',LEGACY,0xe286+4*i) for i in range(24))})
CHARS = ''.join(map(chr,range(32,127))) + '♪'
GUARD = threading.RLock()
_RETIRED = {}

def cell_offset(g,x,y):
    yy = y + (g % 8)*32
    return 0x60 + (g//8)*4096 + ((yy//8)*4+x//8)*32 + (yy%8)*4 + (x%8)//2

# Mask of precisely the bytes that a generated font is permitted to change.
_mask = bytearray(len(LEGACY))
for ch in CHARS:
    if ch == '♪': continue # immutable, known-good music note
    g=GLYPHS[ch]
    for y in range(32):
        for x in range(0,32,2): _mask[cell_offset(g,x,y)]=1
    _mask[0xe070+3*g:0xe073+3*g]=b'\1'*3
_FIXED = bytes(v for i,v in enumerate(LEGACY) if not _mask[i])

def validate(blob):
    if len(blob)!=len(LEGACY) or bytes(v for i,v in enumerate(blob) if not _mask[i]) != _FIXED:
        raise ValueError('Native font resource has unexpected size or structure')
    for ch in CHARS:
        if ch == "♪": continue
        p=0xe070+3*GLYPHS[ch]
        left,ink,advance=blob[p:p+3]
        if left>30 or ink>29 or not 1<=advance<=32:
            raise ValueError('Native font has invalid glyph metrics')
    return blob

def _read_resource(path):
    # Bound even local cache reads; never trust a renamed input file.
    with path.open('rb') as f: blob=f.read(len(LEGACY)+1)
    return validate(blob)

@lru_cache(maxsize=80)
def resource(key):
    if key=='legacy': return LEGACY
    if key in PRESETS: return _read_resource(ROOT / ('font_'+key+'.bin'))
    if not isinstance(key,str) or not re.fullmatch(r'user_[0-9a-f]{16}',key): raise ValueError('Unknown font')
    return _read_resource(CUSTOM/(key+'.bin'))

def resolve(key):
    try: resource(key); return key
    except (OSError,ValueError,TypeError):
        try: resource(DEFAULT_FONT); return DEFAULT_FONT
        except (OSError,ValueError): return 'legacy'

def catalogue():
    out={k:v for k,v in PRESETS.items() if resolve(k)==k}
    for p in sorted(CUSTOM.glob('user_*.json'))[:MAX_CUSTOM]:
        try:
            key=p.stem
            resource(key)
            if p.stat().st_size>4096: continue
            name=json.loads(p.read_text(encoding='utf8'))['name']
            if isinstance(name,str) and name: out[key]=name[:100]
        except (OSError,ValueError,KeyError,TypeError): pass
    return out

def known(blob):
    # Exact-match recognition, including retired cached resources in case a
    # prior session ended without cleanup. Never accept arbitrary RFNU files.
    with GUARD:
        if blob==LEGACY or blob in _RETIRED.values(): return True
        keys=list(PRESETS)+[p.stem for p in sorted(CUSTOM.glob('user_*.bin'))[:MAX_CACHED]]
        for k in keys:
            try:
                if blob==resource(k): return True
            except (OSError,ValueError): pass
        return False

@lru_cache(maxsize=80)
def advances(key):
    b=resource(key)
    return {ch:b[0xe070+3*g+2] for ch,g in GLYPHS.items()}

def width(text,size,key=DEFAULT_FONT):
    a=advances(resolve(key))
    return sum(a.get(ch,a['?']) for ch in text)*size/29

def convert(data):
    """Rasterize ASCII and music note into the fixed 32x32 cells, GX I4 tiled."""
    from PIL import Image, ImageDraw, ImageFont
    if not 12<=len(data)<=MAX_FILE or data[:4] not in (b'\x00\x01\x00\x00',b'OTTO',b'true'):
        raise ValueError('Select a supported TTF or OTF font (maximum 16 MB)')
    font=ImageFont.truetype(io.BytesIO(data),27)
    # Missing characters use the known V10 glyph, rather than rendering tofu.
    def bounds(ch):
        box=font.getbbox(ch,anchor='ls')
        if any(abs(v)>512 for v in box): raise ValueError('Font glyph dimensions out of bounds')
        return box
    bounds('\U0010ffff')
    missing=bytes(font.getmask('\U0010ffff'))
    b=bytearray(LEGACY)
    rendered=0
    for ch in CHARS:
        if ch=='♪': continue # verified, consistent music note for every font
        g=GLYPHS[ch]
        left,top,right,bottom=bounds(ch)
        if ch!=' ' and bytes(font.getmask(ch))==missing: continue
        if ch.isascii() and ch.isalnum(): rendered+=1
        if ch==' ':
            ink=0; advance=max(1,min(30,round(font.getlength(ch)))); im=Image.new('L',(32,32))
        else:
            # Fit unusual wide/tall glyphs without touching adjacent cells.
            if right-left>512 or bottom-top>512: raise ValueError('Font glyph dimensions out of bounds')
            raw=Image.new('L',(max(1,right-left),max(1,bottom-top)))
            ImageDraw.Draw(raw).text((-left,-top),ch,font=font,fill=255,anchor='ls')
            scale=min(1.,29/max(1,raw.width),31/max(1,raw.height),24/max(1,-top),6/max(1,bottom))
            if scale<1: raw=raw.resize((max(1,round(raw.width*scale)),max(1,round(raw.height*scale))),Image.Resampling.LANCZOS)
            im=Image.new('L',(32,32)); y=max(1,min(32-raw.height,25+round(top*scale)))
            im.paste(raw,(1,y)); ink=min(29,raw.width)
            advance=max(ink+1,min(32,round(font.getlength(ch)*scale)))
        # The cell's top/left padding matches the existing resource.
        for y in range(32):
            for x in range(0,32,2):
                b[cell_offset(g,x,y)]=((im.getpixel((x,y))+8)//17<<4)|((im.getpixel((x+1,y))+8)//17)
        p=0xe070+3*g
        b[p:p+3]=bytes((0 if ink else advance,ink,advance))
    if rendered<26: raise ValueError('Font does not contain enough Latin letters or numbers')
    # Tabular figures prevent the set score jumping as numbers change. Keep
    # glyph bitmaps proportional; center narrower figures in a common advance.
    digits=[0xe070+3*GLYPHS[str(i)] for i in range(10)]
    advance=max(max(b[p+1]+1,b[p+2]) for p in digits)
    for p in digits:
        b[p]=(advance-b[p+1])//2; b[p+2]=advance
    result=validate(bytes(b))
    family,style=font.getname()
    return result, (' '.join((family,style))).strip()[:70]

def _import_font(path):
    path=Path(path)
    if path.suffix.lower() not in ('.ttf','.otf') or path.stat().st_size>MAX_FILE:
        raise ValueError('Select a TTF or OTF file up to 16 MB')
    with path.open('rb') as f: data=f.read(MAX_FILE+1)
    key='user_'+hashlib.sha256(data).hexdigest()[:16]
    blob,name=convert(data)
    name=''.join(ch for ch in name if ch.isprintable()).strip() or 'Custom font'
    with GUARD:
        CUSTOM.mkdir(parents=True,exist_ok=True)
        if not (CUSTOM/(key+'.json')).exists() and len(list(CUSTOM.glob('user_*.json')))>=MAX_CUSTOM:
            raise ValueError('Custom font limit reached (32); remove an unused font first')
        if not (CUSTOM/(key+'.bin')).exists() and len(list(CUSTOM.glob('user_*.bin')))>=MAX_CACHED:
            raise ValueError('Native font recovery cache is full (64 resources)')
        # Only converted, validated resources are retained, never the source file.
        for ext,value in (('.bin',blob),('.json',json.dumps({'name':name+' ['+key[-6:]+']'},ensure_ascii=False).encode('utf8'))):
            dest=CUSTOM/(key+ext); tmp=dest.with_suffix(ext+'.tmp'); tmp.write_bytes(value); tmp.replace(dest)
        resource.cache_clear(); advances.cache_clear()
    return key

def remove_font(key):
    if not re.fullmatch(r'user_[0-9a-f]{16}',key): raise ValueError('Only imported fonts can be removed')
    with GUARD:
        # Keep the validated bitmap available for restoration while this process
        # may still own the live resource. Hide it from the persistent catalogue.
        _RETIRED[key]=resource(key)
        (CUSTOM/(key+'.json')).unlink(missing_ok=True)
        # Retain the bounded recovery cache across restarts; a retired font is
        # not selectable from the catalogue. Reimporting restores its entry.


def import_font(path):
    try:
        return _import_font(path)
    except Exception:
        import traceback
        try:
            CUSTOM.mkdir(parents=True, exist_ok=True)
            with (CUSTOM / "import-errors.log").open("a", encoding="utf8") as log:
                traceback.print_exc(file=log)
        except OSError:
            pass
        raise
