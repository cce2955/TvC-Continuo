"""Find aligned big-endian DOL words that point at native text routines.

This is a bounded offline scan of the shipped DOL image. Matches in data are
pointer candidates only; they do not prove a call or runtime reachability.
"""
from __future__ import annotations

import hashlib
import struct
import zipfile
from pathlib import Path


ARCHIVE = Path("TvC_Recomp Package.zip")
OUTPUT = Path("research/agent_mapping/native_text_function_pointer_hits.txt")
TARGETS = {
    0x80135828: "CreateNativeTextFromStyleDescriptor",
    0x80135AF4: "SetNativeTextContentFromResource",
    0x80135CA0: "SetNativeTextPositionCandidate",
    0x80135A00: "ReleaseNativeTextSlot",
    0x8013BBFC: "RenderNativeTextObject",
}


def main() -> None:
    with zipfile.ZipFile(ARCHIVE) as archive:
        dol = archive.read("main.dol")
    offsets = struct.unpack_from(">18I", dol, 0)
    addresses = struct.unpack_from(">18I", dol, 0x48)
    sizes = struct.unpack_from(">18I", dol, 0x90)
    sections = [(o, a, s, i, "text" if i < 7 else "data")
                for i, (o, a, s) in enumerate(zip(offsets, addresses, sizes)) if o and s]

    def offset_for_runtime(address: int) -> int | None:
        for file_off, base, size, _index, _kind in sections:
            if base <= address < base + size:
                return file_off + address - base
        return None

    def describe_runtime_address(address: int) -> str:
        file_off = offset_for_runtime(address)
        if file_off is None:
            return "unmapped"
        section = next(item for item in sections
                       if item[0] <= file_off < item[0] + item[2])
        off, _base, _size, index, kind = section
        raw = dol[file_off:file_off + 16].hex(" ")
        return f"{kind}[{index}] file=0x{file_off:08X} bytes={raw}"

    lines = [f"main.dol sha256={hashlib.sha256(dol).hexdigest()}",
             "Aligned big-endian pointer candidates; data matches are not call evidence."]
    for target, name in TARGETS.items():
        needle = struct.pack(">I", target)
        hits = []
        start = 0
        while True:
            offset = dol.find(needle, start)
            if offset < 0:
                break
            if offset % 4 == 0:
                section = next((item for item in sections
                                if item[0] <= offset < item[0] + item[2]), None)
                if section is None:
                    owner = "outside DOL sections"
                else:
                    off, base, _size, index, kind = section
                    runtime = base + offset - off
                    owner = f"{kind}[{index}] runtime=0x{runtime:08X}"
                    lo = max(off, offset - 0x10)
                    hi = min(off + section[2], offset + 0x14)
                    context = " ".join(f"{pos:08X}:{struct.unpack_from('>I', dol, pos)[0]:08X}"
                                       for pos in range(lo, hi - 3, 4))
                    symbol_ptr = struct.unpack_from(">I", dol, offset - 4)[0] if offset >= 4 else 0
                    following = struct.unpack_from(">I", dol, offset + 4)[0]
                    hits.append(f"file=0x{offset:08X} {owner}\n"
                                f"  surrounding words: preceding=0x{symbol_ptr:08X} "
                                f"({describe_runtime_address(symbol_ptr)}), "
                                f"following=0x{following:08X}\n  nearby words: {context}")
                    start = offset + 1
                    continue
                hits.append(f"file=0x{offset:08X} {owner}")
            start = offset + 1
        lines.append(f"\n0x{target:08X} {name}: {len(hits)} aligned matches")
        lines.extend(hits or ["  none"])

    OUTPUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Saved {OUTPUT} ({len(lines)} lines)")


if __name__ == "__main__":
    main()
