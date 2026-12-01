"""Minimal read-only PPC disassembly for native font vtable targets.

Uses known vtable entry points in the original DOL and decodes only common
integer/control instructions. It does not write to or modify a Ghidra program.
"""
from __future__ import annotations

import struct
import zipfile
from pathlib import Path

archive = zipfile.ZipFile('TvC_Recomp Package.zip')
dol = archive.read('main.dol')
offsets = struct.unpack_from('>18I', dol, 0)
addresses = struct.unpack_from('>18I', dol, 0x48)
sizes = struct.unpack_from('>18I', dol, 0x90)
sections = [(o, a, s) for o, a, s in zip(offsets, addresses, sizes) if o and s]


def runtime_to_file(address: int) -> int:
    for off, base, size in sections:
        if base <= address < base + size:
            return off + address - base
    raise ValueError(f'Wii address {address:#x} is outside DOL sections')


def sx(value: int, bits: int) -> int:
    sign = 1 << (bits - 1)
    return (value ^ sign) - sign


def decode(address: int, word: int) -> str:
    op = word >> 26
    rt, ra, rb = (word >> 21) & 31, (word >> 16) & 31, (word >> 11) & 31
    imm = sx(word & 0xffff, 16)
    if op == 14:
        return f'addi r{rt},r{ra},{imm}'
    if op == 15:
        return f'addis r{rt},r{ra},{imm}'
    if op == 10:
        return f'cmplwi cr{(word >> 23) & 7},r{ra},{word & 0xffff:#x}'
    if op == 11:
        return f'cmpwi cr{(word >> 23) & 7},r{ra},{imm}'
    if op in (24, 25):
        return f'{"ori" if op == 24 else "oris"} r{ra},r{rt},{word & 0xffff:#x}'
    if op in (32, 33, 34, 36, 37, 40, 42, 44, 46):
        names = {32: 'lwz', 33: 'lwzu', 34: 'lbz', 36: 'stw', 37: 'stwu',
                 40: 'lhz', 42: 'lha', 44: 'sth', 46: 'lmw'}
        return f'{names[op]} r{rt},{imm}(r{ra})'
    if op == 16:
        disp = sx(word & 0xfffc, 16)
        return f'bc bo={(word >> 21) & 31},bi={(word >> 16) & 31},{address + disp:#x}'
    if op == 18:
        disp = sx(word & 0x03fffffc, 26)
        return f'b{ "l" if word & 1 else ""} {address + disp:#x}'
    if op == 19:
        if word == 0x4e800020:
            return 'blr'
        if word == 0x4e800420:
            return 'bctr'
        xo = (word >> 1) & 0x3ff
        if xo == 16:
            return 'bclr'
        if xo == 528:
            return 'bcctr'
    if op == 31:
        xo = (word >> 1) & 0x3ff
        if xo == 444:
            return f'or r{ra},r{rt},r{rb}'
        if xo == 266:
            return f'add r{rt},r{ra},r{rb}'
        if xo == 40:
            return f'subf r{rt},r{ra},r{rb}'
        if xo == 339:
            return f'mfspr r{rt},spr={(word >> 11) & 0x3ff}'
        if xo == 467:
            return f'mtspr spr={(word >> 11) & 0x3ff},r{rt}'
    return f'.long {word:#010x}'


targets = [0x80137048, 0x801373ac, 0x801374b0,
           0x80137844, 0x8013783c, 0x8013782c]
lines = []
for target in targets:
    file_off = runtime_to_file(target)
    lines.append(f'WII_RUNTIME={target:#010x} DOL_OFFSET={file_off:#08x}')
    for index in range(64):
        pc = target + index * 4
        word = struct.unpack_from('>I', dol, file_off + index * 4)[0]
        lines.append(f'{pc:08x}: {word:08x} {decode(pc, word)}')
        if word == 0x4e800020:
            break
    lines.append('')

Path('research/agent_mapping/native_font_methods_disassembly.txt').write_text(
    '\n'.join(lines), encoding='utf-8')
print('saved', len(lines), 'lines')
