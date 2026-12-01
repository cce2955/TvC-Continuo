"""Read-only PPC context around the DOL's native-text wrapper call.

Reads the already-shipped main.dol inside TvC_Recomp Package.zip. It does not
connect to or alter Ghidra and does not modify the game binary.
"""
from __future__ import annotations

import struct
import zipfile
from pathlib import Path

archive = zipfile.ZipFile("TvC_Recomp Package.zip")
dol = archive.read("main.dol")
offsets = struct.unpack_from(">18I", dol, 0)
addresses = struct.unpack_from(">18I", dol, 0x48)
sizes = struct.unpack_from(">18I", dol, 0x90)
sections = [(o, a, s) for o, a, s in zip(offsets, addresses, sizes) if o and s]


def file_offset(address: int) -> int:
    for off, base, size in sections:
        if base <= address < base + size:
            return off + address - base
    raise ValueError(hex(address))


def word_at(address: int) -> int:
    return struct.unpack_from(">I", dol, file_offset(address))[0]


def sx(v: int, bits: int) -> int:
    return (v ^ (1 << (bits - 1))) - (1 << (bits - 1))


def decode(pc: int, w: int) -> str:
    op = w >> 26
    rt, ra, rb = (w >> 21) & 31, (w >> 16) & 31, (w >> 11) & 31
    imm = sx(w & 0xffff, 16)
    if op == 14: return f"addi r{rt},r{ra},{imm}"
    if op == 15: return f"addis r{rt},r{ra},{imm}"
    if op == 10: return f"cmplwi cr{(w >> 23) & 7},r{ra},{w & 0xffff:#x}"
    if op == 11: return f"cmpwi cr{(w >> 23) & 7},r{ra},{imm}"
    if op in (24, 25): return f"{'ori' if op == 24 else 'oris'} r{ra},r{rt},{w & 0xffff:#x}"
    if op in (32, 34, 36, 37, 40, 42, 44):
        n = {32:'lwz',34:'lbz',36:'stw',37:'stwu',40:'lhz',42:'lha',44:'sth'}[op]
        return f"{n} r{rt},{imm}(r{ra})"
    if op == 16:
        d = sx(w & 0xfffc, 16)
        return f"bc bo={(w >> 21) & 31},bi={(w >> 16) & 31},{pc+d:#x}"
    if op == 18:
        d = sx(w & 0x03fffffc, 26)
        return f"b{'l' if w & 1 else ''} {pc+d:#x}"
    if op == 19 and w == 0x4e800020: return "blr"
    if op == 19:
        xo = (w >> 1) & 0x3ff
        spr = ((w >> 16) & 0x1f) | (((w >> 11) & 0x1f) << 5)
        if xo == 339: return f"mfspr r{rt},{spr}"
        if xo == 467: return f"mtspr {spr},r{rt}"
    if op == 31:
        xo = (w >> 1) & 0x3ff
        if xo == 266: return f"add r{rt},r{ra},r{rb}"
        if xo == 444: return f"or r{ra},r{rt},r{rb}"
        if xo == 23: return f"lwzx r{rt},r{ra},r{rb}"
        if xo == 40: return f"subf r{rt},r{ra},r{rb}"
    return f".long {w:#010x}"


site = 0x800E8C24
wrapper = 0x80135828
site_off = file_offset(site)
lines = [f"main.dol sha256={__import__('hashlib').sha256(dol).hexdigest()}",
         f"callsite runtime={site:#010x} file_offset={site_off:#x} wrapper={wrapper:#010x}"]

# Locate nearby stack-frame setup candidates without assuming recomp chunk bounds
starts = []
for pc in range(site - 0x2000, site, 4):
    w = word_at(pc)
    if w >> 26 == 37 and ((w >> 21) & 31) == 1 and ((w >> 16) & 31) == 1:
        starts.append((pc, sx(w & 0xffff, 16)))
lines.append("nearby_stwu_r1=" + ", ".join(f"{pc:#x}:{imm}" for pc, imm in starts[-20:]))

# Show raw-decoded instructions around the actual callsite.
for pc in range(site - 0x80, site + 0x20, 4):
    w = word_at(pc)
    lines.append(f"{pc:08x} {w:08x} {decode(pc, w)}")

# The interpreter dispatch table base is formed at 0x800E7090 by lis/addi.
# These entries map script opcodes to handler entries; they are not guessed
# from recomp chunk boundaries.
dispatch_table = 0x8036CD9C
for opcode in (0x5D, 0x5E, 0x5F):
    handler = struct.unpack_from(">I", dol, file_offset(dispatch_table) + opcode * 4)[0]
    lines.append(f"opcode_{opcode:02x}_handler={handler:#010x}")

# Scan original DOL text sections for direct PPC `bl` calls to each relevant
# native text API.
for target in (wrapper, 0x80135AF4, 0x80135CA0):
    callers = []
    for off, base, size in sections[:7]:
        for delta in range(0, size - 3, 4):
            pc = base + delta
            w = struct.unpack_from(">I", dol, off + delta)[0]
            if w >> 26 == 18 and (w & 1) and ((pc + sx(w & 0x03fffffc, 26)) & 0xffffffff) == target:
                callers.append(pc)
    lines.append(f"direct_bl_{target:08x}=" + ", ".join(hex(x) for x in callers))

out = Path("research/agent_mapping/native_text_callsite_disassembly.txt")
out.write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"saved {out} ({len(lines)} lines)")
print("\n".join(lines[:36]))
