"""Update the installed V12 HUD without changing executable code."""
import struct
import time
from native_tournament_v12 import hook, read, owned, put, pack, u, MARK, status

hook()
if read(0x80000000, 6) != b'STKE08' or not owned():
    raise SystemExit('Install V12 first; no changes made.')
rows = [
    ('Player 1 2-1 Player 2', -120, 20, 26),
    ('testing', -45, -80, 30),
    ('This is a test, this better work out', -190, -240, 24),
]
blob = b''
for text, x, y, size in rows:
    b = text.encode('utf-16-be')
    blob += struct.pack('>Ifff4sfII', 1, x, y, size, b'\xff'*4, 2.5, len(b)//2, 0) + b.ljust(128, b'\0')
assert len(blob) == 480
put(MARK+480, pack(0))
# Allow an in-flight draw to finish before modifying its command storage.
for _ in range(30):
    before = (u(MARK+468), u(MARK+472))
    time.sleep(0.1)
    if before[0] == before[1] and before == (u(MARK+468), u(MARK+472)):
        break
else:
    raise SystemExit('Renderer did not settle; HUD left hidden.')
if not owned():
    raise SystemExit('V12 ownership changed; aborting.')
put(MARK+840, blob)
put(MARK+480, pack(1))
status()
print('Preview text updated.')
