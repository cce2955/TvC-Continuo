"""Read-only snapshot of the native text manager in the single active Dolphin.

This uses Continuo's existing Dolphin readers and performs no writes, code
patches, debugger actions, or game-state changes.
"""
from __future__ import annotations

import struct
import subprocess
import sys
import json
from pathlib import Path


sys.path.insert(0, str(Path("tdp-modules").resolve()))
from tvcgui.features.combat.research_capture import FighterSampler, SLOT_ADDRESSES
from tvcgui.platform import dolphin


MANAGER = 0x8046222C
OUT = Path("research/agent_mapping/native_text_manager_live_snapshot.txt")


def read_u32(address: int) -> int | None:
    raw = dolphin.rbytes(address, 4)
    return struct.unpack(">I", raw)[0] if raw and len(raw) == 4 else None


def pointer_status(pointer: int | None, size: int) -> str:
    if not isinstance(pointer, int) or pointer == 0:
        return "null/unavailable"
    if not dolphin.addr_in_ram(pointer) or not dolphin.addr_in_ram(pointer + size - 1):
        return "outside Wii RAM range"
    return "range valid; readable=" + str(len(dolphin.rbytes(pointer, size)) == size)


def dolphin_processes() -> list[dict]:
    command = "$p=@(Get-Process -Name Dolphin -ErrorAction SilentlyContinue | " \
              "Select-Object Id,Path); $p | ConvertTo-Json -Compress"
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                            capture_output=True, text=True, timeout=5, check=True)
    raw = result.stdout.strip()
    if not raw:
        return []
    value = json.loads(raw)
    return value if isinstance(value, list) else [value]


def main() -> None:
    before = dolphin_processes()
    if len(before) != 1:
        raise RuntimeError(f"Read-only probe requires exactly one Dolphin process; observed {len(before)}")
    info = dolphin.connection_info()
    if not dolphin.dme.is_hooked():
        dolphin.dme.hook()
    if not dolphin.dme.is_hooked():
        raise RuntimeError("DME did not attach; no memory was read")
    after = dolphin_processes()
    if len(after) != 1 or after[0].get("Id") != before[0].get("Id"):
        raise RuntimeError("Dolphin process identity changed during attach; no memory was read")

    lines = ["Read-only native text manager probe", f"Dolphin process verified by PowerShell: {before[0]}",
             f"Continuo process inventory: {info.get('candidates', []) or 'unavailable in this interpreter'}",
             f"DME hooked in this process: {dolphin.dme.is_hooked()}"]
    sampler = FighterSampler()
    fighter_rows = []
    for slot in SLOT_ADDRESSES:
        sample = sampler.sample(slot, advanced=False)
        fighter_rows.append((slot, sample.get("actor"), sample.get("character_id"), sample.get("status")))
    lines.append("Fighter validation:")
    for slot, actor, character_id, status in fighter_rows:
        lines.append(f"  {slot}: actor={('0x%08X' % actor) if actor else 'unavailable'} "
                     f"character={character_id} status={status}")

    validated = any(isinstance(actor, int) and character_id is not None and str(status).startswith("validated actor")
                    for _slot, actor, character_id, status in fighter_rows)
    if not validated:
        lines.append("TvC fighter validation failed; manager was not inspected further.")
    else:
        lines.append(f"Manager 0x{MANAGER:08X} range: {pointer_status(MANAGER, 0x960)}")
        lines.append("Font/resource pool (16 entries, manager +0x600):")
        for index in range(16):
            pointer = read_u32(MANAGER + 0x600 + index * 4)
            if pointer:
                lines.append(f"  font[{index}]={pointer:08X} {pointer_status(pointer, 0x14)}")
        lines.append("Text-object pool (64 entries, manager +0x640):")
        for index in range(64):
            pointer = read_u32(MANAGER + 0x640 + index * 4)
            if not pointer:
                continue
            status = pointer_status(pointer, 0x448)
            if status.endswith("readable=True"):
                obj = dolphin.rbytes(pointer, 0x448)
                glyph_count = struct.unpack_from(">I", obj, 4)[0]
                glyph_records = struct.unpack_from(">I", obj, 0x434)[0]
                lines.append(f"  text[{index}]={pointer:08X} {status} glyph_count_raw={glyph_count} "
                             f"glyph_records=0x{glyph_records:08X} "
                             f"glyph_range={pointer_status(glyph_records, max(4, min(glyph_count, 0x2000) * 0x74))}")
            else:
                lines.append(f"  text[{index}]={pointer:08X} {status}")
        lines.append("Per-slot render state:")
        for index in range(64):
            pointer = read_u32(MANAGER + 0x754 + index * 8)
            parameter = read_u32(MANAGER + 0x758 + index * 8)
            if pointer or parameter:
                lines.append(f"  state[{index}]={('0x%08X' % pointer) if pointer else 'unavailable'} "
                             f"parameter={parameter} range={pointer_status(pointer, 0x35C)}")

    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Saved read-only snapshot to {OUT}")


if __name__ == "__main__":
    main()
