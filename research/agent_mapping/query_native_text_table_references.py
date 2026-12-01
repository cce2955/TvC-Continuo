"""Read existing Ghidra references to native text API metadata entries."""
from pathlib import Path
import ghidra_bridge


OUT = Path("research/agent_mapping/native_text_table_ghidra_references.txt")
TABLE_ENTRY_OFFSETS = {
    "create": 0x0034549C,
    "release": 0x003454B4,
    "set_content": 0x003454CC,
    "set_position": 0x003454FC,
    "renderer": 0x0034597C,
}

b = ghidra_bridge.GhidraBridge()
if b.remote_eval("currentProgram.getName()") != "main.dol":
    raise RuntimeError("Expected the already-open main.dol Ghidra program")
b.remote_exec(r"""
rm_native_text_refs = currentProgram.getReferenceManager()
def native_text_refs_at(address):
    target = toAddr(address)
    return [str(r.getFromAddress()) + " type=" + str(r.getReferenceType())
            for r in rm_native_text_refs.getReferencesTo(target)]
""")
lines = ["Ghidra reference-manager query; no analysis or database edits performed."]
for name, offset in TABLE_ENTRY_OFFSETS.items():
    refs = b.remote_eval("native_text_refs_at(value)", value=offset)
    lines.append(f"{name} table word 0x{offset:08X}: {refs or 'no recorded references'}")
OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"Saved references for {len(TABLE_ENTRY_OFFSETS)} entries to {OUT}")
