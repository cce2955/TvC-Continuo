"""Read-only mapping check for the native text render-list dispatcher.

Reads only main.dol from the local recomp package ZIP. It does not alter the
archive, Ghidra program, or a running game.
"""
from __future__ import annotations

import struct
import zipfile
from pathlib import Path


PACKAGE = Path("TvC_Recomp Package.zip")
TABLE_RUNTIME = 0x80387858
TEXT_RENDER_RUNTIME = 0x8013BBFC
TEXT_HANDLER_RUNTIME = 0x80159604
TEXT_CALLSITE_RUNTIME = 0x80159608
TEXT_TYPE = 25


def runtime_to_file_offset(dol: bytes, runtime_address: int) -> tuple[int, int]:
    file_offsets = struct.unpack_from(">18I", dol, 0)
    ram_addresses = struct.unpack_from(">18I", dol, 0x48)
    sizes = struct.unpack_from(">18I", dol, 0x90)
    for section in range(18):
        start = ram_addresses[section]
        size = sizes[section]
        if size and start <= runtime_address < start + size:
            return file_offsets[section] + runtime_address - start, section
    raise ValueError(f"Runtime address {runtime_address:#010x} is not in an initialized DOL section")


def main() -> None:
    with zipfile.ZipFile(PACKAGE) as archive:
        dol = archive.read("main.dol")

    table_offset, section = runtime_to_file_offset(dol, TABLE_RUNTIME)
    entries = [struct.unpack_from(">I", dol, table_offset + i * 4)[0] for i in range(26)]
    print(f"DOL table runtime={TABLE_RUNTIME:#010x} file_offset={table_offset:#010x} section={section}")
    print("index,entry_runtime")
    for index, entry in enumerate(entries):
        print(f"{index},{entry:#010x}")

    selected = entries[TEXT_TYPE]
    print(f"type_{TEXT_TYPE}_handler={selected:#010x}")
    print(f"expected_handler={TEXT_HANDLER_RUNTIME:#010x}")
    print(f"handler_callsite={TEXT_CALLSITE_RUNTIME:#010x} renderer={TEXT_RENDER_RUNTIME:#010x}")
    if selected != TEXT_HANDLER_RUNTIME:
        raise SystemExit("Type-25 table entry differs from the documented native-text handler")


if __name__ == "__main__":
    main()
