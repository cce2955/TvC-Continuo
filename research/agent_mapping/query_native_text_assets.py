"""Read-only query for native text/font and VS UI resource references."""
import ghidra_bridge

b = ghidra_bridge.GhidraBridge()
if b.remote_eval('currentProgram.getName()') != 'main.dol':
    raise RuntimeError('Expected the existing main.dol program')

b.remote_exec(r'''
from ghidra.program.model.data import StringDataInstance
listing = currentProgram.getListing()
refs = currentProgram.getReferenceManager()
fm = currentProgram.getFunctionManager()
out = []
terms = ('font', 'glyph', 'win', 'wins', 'new hero', 'menu/main/vs',
         'miniresult', 'point_result', 'message', 'text')
for data in listing.getDefinedData(True):
    try:
        value = data.getValue()
        s = str(value)
    except Exception:
        continue
    if not s or len(s) > 180 or not any(t in s.lower() for t in terms):
        continue
    # Limit generic SDK/debug strings; keep UI/resource names and likely labels.
    if not any(t in s.lower() for t in ('font', 'glyph', 'menu/', 'result',
                                          'new hero', 'wins', 'win', 'text')):
        continue
    source_refs = list(refs.getReferencesTo(data.getAddress()))
    callers = []
    for ref in source_refs[:10]:
        f = fm.getFunctionContaining(ref.getFromAddress())
        callers.append(str(ref.getFromAddress()) + ' in ' +
                       (str(f.getEntryPoint()) + ' ' + f.getName() if f else '<no function>'))
    out.append(str(data.getAddress()) + ' | ' + s.replace('\n', '\\n') +
                ' | xrefs=' + '; '.join(callers))
native_text_results = '\n'.join(out[:160])
matches = []
it = fm.getFunctions(True)
while it.hasNext():
    f = it.next()
    n = str(f.getName()).lower()
    if any(t in n for t in ('font', 'text', 'message', 'glyph')):
        matches.append(str(f.getEntryPoint()) + ' ' + f.getName())
native_function_results = '\n'.join(matches[:250])
font_related = []
it = fm.getFunctions(True)
while it.hasNext():
    f = it.next()
    a = int(f.getEntryPoint().getOffset())
    if 0x00120000 <= a < 0x00128000:
        font_related.append(str(f.getEntryPoint()) + ' ' + f.getName())
native_area_results = '\n'.join(font_related)
''')
print(b.remote_eval('native_area_results'))
