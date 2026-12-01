"""First-to test using installed V12 and Continuo's existing VS win counts."""
import argparse
import struct
import time
from pathlib import Path
from native_tournament_v12 import hook, read, owned, put, pack, u, MARK, BASE, PAYLOAD, SLOTS
from tvcgui.features.training.win_counter_window import read_win_count


def update(rows):
    blob = bytearray()
    for text, x, y, size in rows:
        b = text.encode('utf-16-be')
        if len(b) > 126 or '\0' in text:
            raise ValueError('Text exceeds 63 UTF-16 units')
        blob.extend(struct.pack('>Ifff4sfII', bool(text), x, y, size, b'\xff'*4, 2.5, len(b)//2, 0) + b.ljust(128, b'\0'))
    if not owned():
        raise RuntimeError('V12 ownership lost')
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


def ensure_installed():
    if read(0x80000000, 6) != b'STKE08':
        raise SystemExit('Wrong game; no writes performed.')
    root = Path(__file__).resolve().parent
    already = owned()
    if not already:
        if any(u(s) != o or u(o) != 0x9421ffe0 for s,o,v in SLOTS):
            raise SystemExit('Unexpected hook; fresh boot with native Gecko disabled.')
        if read(BASE, len(PAYLOAD)) != bytes(len(PAYLOAD)):
            raise SystemExit('Scratch occupied; fresh boot required.')
    original = (root / 'tvc_font_original.bin').read_bytes()
    replacement = (root / 'tvc_font_v10.bin').read_bytes()
    addr = 0x90A92620
    print('Waiting for known font resource (enter a match if necessary)...', flush=True)
    deadline = time.monotonic() + 120
    while True:
        if read(0x80000000, 6) != b'STKE08':
            raise SystemExit('Game changed.')
        current = read(addr, len(original))
        if current in (original, replacement):
            break
        if time.monotonic() >= deadline:
            raise SystemExit('Known font not found; no font writes performed.')
        time.sleep(.5)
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
    if any(u(s) != o or u(o) != 0x9421ffe0 for s,o,v in SLOTS) or read(BASE,len(PAYLOAD)) != bytes(len(PAYLOAD)):
        raise SystemExit('Renderer preconditions changed; no activation.')
    blob = bytearray(PAYLOAD)
    struct.pack_into('>I', blob, 84+480, 0)
    blob[84+840:84+840+480] = bytes(480)
    put(BASE, blob)
    if any(u(s) != o for s,o,v in SLOTS):
        raise SystemExit('Slot changed; no activation.')
    for s,o,v in SLOTS:
        put(s, pack(v))
    if not owned():
        raise RuntimeError('Renderer verification failed.')
    print('V12 renderer installed live.')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--p1', default='')
    p.add_argument('--p2', default='')
    p.add_argument('--ft', type=int, default=3)
    p.add_argument('--p1-edge', type=float, default=-235)
    p.add_argument('--p2-edge', type=float, default=235)
    p.add_argument('--y', type=float, default=95)
    p.add_argument('--size', type=float, default=20)
    a = p.parse_args()
    if not 1 <= a.ft <= 999 or not 8 <= a.size <= 40:
        p.error('FT must be 1–999; size 8–40')
    for name in (a.p1, a.p2):
        if len(name.encode('utf-16-be')) > 80 or '\0' in name:
            p.error('Names limited to 40 UTF-16 units')
    hook()
    ensure_installed()
    winner = ''
    def rows():
        # Approximate proportional font width; calibrate against screenshot.
        return [(a.p1, a.p1_edge-len(a.p1)*a.size*.56, a.y, a.size),
                (a.p2, a.p2_edge, a.y, a.size),
                (winner, -len(winner)*30*.28, -80, 30)]
    update(rows())
    print('Watching native VS counters. Ctrl+C stops watching and hides custom text.')
    previous = None
    candidate = None
    last_draw = u(MARK+468)
    try:
        while True:
            time.sleep(.25)
            if not owned():
                raise RuntimeError('V12 ownership lost')
            draw = u(MARK+468)
            active = draw != last_draw
            last_draw = draw
            if not active:
                candidate = None
                continue
            counts = tuple(read_win_count(player, bank_name='VS') for player in ('P1','P2'))
            if None in counts:
                candidate = None
                continue
            if counts != candidate:
                candidate = counts
                continue
            if counts != previous:
                print('Native wins:', counts, flush=True)
                previous = counts
            if not winner:
                reached = [i for i,c in enumerate(counts) if c >= a.ft]
                if len(reached) == 1:
                    i = reached[0]
                    winner = ((a.p1,a.p2)[i] or f'Player {i+1}') + ' wins the set!'
                    update(rows())
                    print(winner, flush=True)
                elif len(reached) == 2:
                    print('Both counters reached target; reset native counts before starting a set.', flush=True)
                    break
    except KeyboardInterrupt:
        pass
    finally:
        if owned():
            put(MARK+480, pack(0))

if __name__ == '__main__':
    main()
