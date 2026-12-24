"""Test subprocess only. Guard known native emulator IO entry points."""
import atexit
import ctypes
import sys
import types
from collections import Counter

attempts = Counter()
def blocked(name):
    def deny(*args, **kwargs):
        attempts[name] += 1
        raise RuntimeError('Offline QA: native emulator IO blocked: '+name)
    return deny

fake = types.ModuleType('dolphin_memory_engine')
fake.__offline_qa__ = True
fake.is_hooked = lambda: False
for name in ('hook', 'un_hook', 'read_bytes', 'write_bytes'):
    setattr(fake, name, blocked('DME.'+name))
sys.modules['dolphin_memory_engine'] = fake

# Preserve ctypes signatures and normal Windows GUI APIs; refuse process-memory calls.
if sys.platform == 'win32':
    _forbidden = {'OpenProcess', 'ReadProcessMemory', 'WriteProcessMemory', 'VirtualQueryEx'}
    class GuardedWinDLL(ctypes.WinDLL):
        def __getitem__(self, name):
            if name in _forbidden:
                return blocked('WinDLL.'+name)
            return super().__getitem__(name)
    ctypes.WinDLL = GuardedWinDLL
    ctypes.windll._dlltype = GuardedWinDLL
    # No cached kernel32 handle should bypass the wrapper.
    ctypes.windll.__dict__.pop('kernel32', None)

@atexit.register
def _report():
    if attempts:
        print('OFFLINE_QA blocked native calls:', dict(attempts), file=sys.stderr)
