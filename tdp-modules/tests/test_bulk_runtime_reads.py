from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def test_attack_ids_use_one_adjacent_block_read(monkeypatch):
    from tvcgui.features.combat import moves

    calls = []
    monkeypatch.setattr(moves, "rbytes", lambda addr, size: calls.append((addr, size)) or b"\x00\x00\x01\x23\x00\x00\x04\x56")
    monkeypatch.setattr(moves, "rd32", lambda _addr: (_ for _ in ()).throw(AssertionError("scalar read used")))

    assert moves.read_attack_ids(0x90000000) == (0x123, 0x456)
    assert calls == [(0x90000000 + moves.ATT_ID_OFF_PRIMARY, 8)]


def test_attack_ids_reuse_supplied_block_without_memory_reads(monkeypatch):
    from tvcgui.features.combat import moves

    monkeypatch.setattr(moves, "rbytes", lambda *_args: (_ for _ in ()).throw(AssertionError("unexpected read")))
    monkeypatch.setattr(moves, "rd32", lambda *_args: (_ for _ in ()).throw(AssertionError("unexpected fallback")))
    block = bytearray(moves.ATT_ID_OFF_SECOND + 4)
    block[moves.ATT_ID_OFF_PRIMARY:moves.ATT_ID_OFF_PRIMARY + 4] = (0x123).to_bytes(4, "big")
    block[moves.ATT_ID_OFF_SECOND:moves.ATT_ID_OFF_SECOND + 4] = (0x456).to_bytes(4, "big")

    assert moves.read_attack_ids(0x90000000, block=block) == (0x123, 0x456)


def test_attack_ids_keep_scalar_fallback_for_short_bulk_read(monkeypatch):
    from tvcgui.features.combat import moves

    monkeypatch.setattr(moves, "rbytes", lambda *_args: b"short")
    calls = []
    monkeypatch.setattr(moves, "rd32", lambda addr: calls.append(addr) or (0x123 if addr == 0x90000000 + moves.ATT_ID_OFF_PRIMARY else 0x456))

    assert moves.read_attack_ids(0x90000000) == (0x123, 0x456)
    assert calls == [0x90000000 + moves.ATT_ID_OFF_PRIMARY, 0x90000000 + moves.ATT_ID_OFF_SECOND]


def test_slot_pointer_range_is_read_once(monkeypatch):
    from tvcgui.runtime import fighter_frames

    slots = list(fighter_frames.SLOTS)
    start = min(ptr for _slot, ptr, _team in slots)
    end = max(ptr for _slot, ptr, _team in slots) + 4
    blob = bytearray(end - start)
    expected = {}
    for index, (_slot, ptr, _team) in enumerate(slots):
        value = 0x90001000 + index * 0x100
        expected[ptr] = value
        offset = ptr - start
        blob[offset:offset + 4] = value.to_bytes(4, "big")

    calls = []
    monkeypatch.setattr(fighter_frames, "rbytes", lambda addr, size: calls.append((addr, size)) or bytes(blob))
    monkeypatch.setattr(fighter_frames, "rd32", lambda _addr: (_ for _ in ()).throw(AssertionError("scalar fallback used")))
    monkeypatch.setattr(fighter_frames, "addr_in_ram", lambda _addr: True)
    monkeypatch.setattr(fighter_frames, "prime_mem2_latch", lambda: None)
    monkeypatch.setattr(fighter_frames, "pick_posy_off_no_jump", lambda _base: 0xF4)

    resolved = fighter_frames.resolve_bases({}, {})
    assert {ptr: base for (_slot, ptr, _team), (_name, _tag, base) in zip(slots, resolved)} == expected
    assert calls == [(start, end - start)]


def test_short_pointer_range_uses_existing_scalar_fallback(monkeypatch):
    from tvcgui.runtime import fighter_frames

    slots = list(fighter_frames.SLOTS)
    pointer_values = {ptr: 0x90002000 + index * 0x100 for index, (_slot, ptr, _team) in enumerate(slots)}
    reads = []
    monkeypatch.setattr(fighter_frames, "rbytes", lambda _addr, _size: b"short")
    monkeypatch.setattr(fighter_frames, "rd32", lambda addr: reads.append(addr) or pointer_values[addr])
    monkeypatch.setattr(fighter_frames, "addr_in_ram", lambda _addr: True)
    monkeypatch.setattr(fighter_frames, "prime_mem2_latch", lambda: None)
    monkeypatch.setattr(fighter_frames, "pick_posy_off_no_jump", lambda _base: 0xF4)

    resolved = fighter_frames.resolve_bases({}, {})
    assert [row[2] for row in resolved] == [pointer_values[ptr] for _slot, ptr, _team in slots]
    assert reads == [ptr for _slot, ptr, _team in slots]
