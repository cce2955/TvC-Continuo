"""Heuristically scan DOL PPC text for materialized native-text table bases.

The output is candidate address construction only. It does not prove that a
matching instruction sequence is reachable or semantically a table access.
"""
from __future__ import annotations

import hashlib
import struct
import zipfile
from pathlib import Path


ARCHIVE = Path("TvC_Recomp Package.zip")
OUTPUT = Path("research/agent_mapping/native_text_metadata_consumer_hits.txt")
RANGES = ((0x80014E00, 0x80015000), (0x80015300, 0x80015400))


def sx(value: int, bits: int) -> int:
    return (value ^ (1 << (bits - 1))) - (1 << (bits - 1))


def main() -> None:
    with zipfile.ZipFile(ARCHIVE) as archive:
        dol = archive.read("main.dol")
    offsets = struct.unpack_from(">18I", dol, 0)
    addresses = struct.unpack_from(">18I", dol, 0x48)
    sizes = struct.unpack_from(">18I", dol, 0x90)
    text = [(off, addr, size, index) for index, (off, addr, size) in
            enumerate(zip(offsets, addresses, sizes)) if index < 7 and off and size]
    lines = [f"main.dol sha256={hashlib.sha256(dol).hexdigest()}",
             "Candidate lis/addi, lis/ori, or lis/load references to native-text metadata ranges."]

    for file_off, runtime_base, size, section_index in text:
        words = [struct.unpack_from(">I", dol, file_off + delta)[0]
                 for delta in range(0, size - 3, 4)]
        for i, word in enumerate(words):
            opcode = word >> 26
            rt = (word >> 21) & 31
            ra = (word >> 16) & 31
            imm = word & 0xFFFF
            # lis rD,0x8001
            if opcode != 15 or ra != 0 or imm != 0x8001:
                continue
            for j in range(i + 1, min(i + 9, len(words))):
                next_word = words[j]
                next_op = next_word >> 26
                next_rt = (next_word >> 21) & 31
                next_ra = (next_word >> 16) & 31
                low = next_word & 0xFFFF
                candidates = []
                pc = runtime_base + i * 4
                next_pc = runtime_base + j * 4
                if next_op == 14 and next_rt == rt and next_ra == rt:
                    candidates.append((0x80010000 + sx(low, 16), "lis/addi"))
                if next_op == 24 and next_ra == rt and next_rt == rt:
                    candidates.append((0x80010000 | low, "lis/ori"))
                # A load from a base register can directly address the table.
                if next_op in (32, 34, 40, 42) and next_ra == rt:
                    candidates.append((0x80010000 + sx(low, 16), "lis/load displacement"))
                for address, form in candidates:
                    if any(lo <= address < hi for lo, hi in RANGES):
                        lines.append(f"text[{section_index}] {pc:08X} -> {next_pc:08X} "
                                     f"{form} candidate=0x{address:08X} "
                                     f"words={word:08X},{next_word:08X}")

    found = len(lines) > 2
    if not found:
        lines.append("No matching materialized address candidates found in DOL text slots 0-6.")
    OUTPUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Saved candidate references to {OUTPUT} ({'some' if found else 'no'} matches)")


if __name__ == "__main__":
    main()
