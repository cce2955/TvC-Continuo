"""Read-only Ghidra listing window query for native font vtable targets."""
import ghidra_bridge

b = ghidra_bridge.GhidraBridge()
if b.remote_eval('currentProgram.getName()') != 'main.dol':
    raise RuntimeError('Expected main.dol')
b.remote_exec(r'''
def text_listing_windows(points, before=0, after=16):
    listing = currentProgram.getListing()
    result = []
    for p in points:
        addr = toAddr(p)
        result.append('WINDOW ' + p)
        # Use existing instructions only; do not disassemble or create functions.
        ins = listing.getInstructionAt(addr)
        if ins is None:
            result.append('  no existing instruction at address')
            continue
        cur = ins
        for _ in range(after):
            if cur is None:
                break
            result.append('  ' + str(cur.getAddress()) + ' ' + str(cur))
            cur = listing.getInstructionAfter(cur.getAddress())
    return '\n'.join(result)
''')
points = ['0x213d28','0x213d74','0x213d80','0x213d8c','0x213d98',
          '0x213dac','0x213dc0','0x213dd0','0x213de0','0x213df0',
          '0x213df8','0x213e08','0x121528','0x12188c','0x121990',
          '0x121d0c','0x121d1c','0x121d24']
print(b.remote_eval('text_listing_windows(points)', points=points))
