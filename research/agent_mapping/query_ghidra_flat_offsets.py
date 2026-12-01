"""Read-only focused Ghidra queries by flat DOL file-image offset."""
import argparse
from pathlib import Path
import ghidra_bridge

p = argparse.ArgumentParser()
p.add_argument('offsets', nargs='+')
p.add_argument('--output', default='research/agent_mapping/flat_offset_excerpt.txt')
a = p.parse_args()
b = ghidra_bridge.GhidraBridge()
if b.remote_eval('currentProgram.getName()') != 'main.dol':
    raise RuntimeError('Expected the existing main.dol program')
b.remote_exec(r'''
from ghidra.app.decompiler import DecompInterface
from ghidra.util.task import ConsoleTaskMonitor
di_flat = DecompInterface()
di_flat.openProgram(currentProgram)
fm_flat = currentProgram.getFunctionManager()
rm_flat = currentProgram.getReferenceManager()
def inspect_flat_offset(offset):
    a = toAddr(offset)
    f = fm_flat.getFunctionContaining(a)
    if f is None:
        return 'No existing function at flat offset ' + offset
    rows = ['FLAT OFFSET ' + offset + ' FUNCTION ' +
            str(f.getEntryPoint()) + ' ' + f.getName()]
    rows.append('ENTRY REFERENCES: ' + ', '.join(
        str(r.getFromAddress()) for r in rm_flat.getReferencesTo(f.getEntryPoint())))
    result = di_flat.decompileFunction(f, 60, ConsoleTaskMonitor())
    rows.append(result.getDecompiledFunction().getC() if result.decompileCompleted()
                else 'DECOMPILE ERROR: ' + result.getErrorMessage())
    return '\n'.join(rows)
''')
parts = [b.remote_eval('inspect_flat_offset(value)', value=value) for value in a.offsets]
Path(a.output).write_text('\n\n'.join(parts), encoding='utf-8')
print(f'Saved {len(parts)} flat-offset queries to {a.output}')
