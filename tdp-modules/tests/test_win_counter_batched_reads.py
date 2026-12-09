from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def test_raw_win_counters_are_batched_and_keep_mirror_max(monkeypatch):
    from tvcgui.features.overlay import editor

    addresses = [int(addr) for player in ("P1", "P2") for addr in editor.RAW_WIN_COUNTERS[player]]
    start = min(addresses)
    end = max(addresses) + 4
    values = {
        editor.RAW_WIN_COUNTERS["P1"][0]: 2,
        editor.RAW_WIN_COUNTERS["P1"][1]: 3,
        editor.RAW_WIN_COUNTERS["P2"][0]: 5,
        editor.RAW_WIN_COUNTERS["P2"][1]: 4,
    }
    blob = bytearray(end - start)
    for addr, value in values.items():
        offset = int(addr) - start
        blob[offset:offset + 4] = value.to_bytes(4, "big")
    calls = []
    monkeypatch.setattr(editor, "rbytes", lambda addr, size: calls.append((addr, size)) or bytes(blob))
    monkeypatch.setattr(editor, "rd32", lambda *_args: (_ for _ in ()).throw(AssertionError("scalar fallback used")))

    assert editor.read_raw_win_counts() == {"P1": 3, "P2": 5}
    assert calls == [(start, end - start)]


def test_raw_win_counters_keep_scalar_fallback(monkeypatch):
    from tvcgui.features.overlay import editor

    calls = []
    monkeypatch.setattr(editor, "rbytes", lambda *_args: b"")
    values = {addr: i + 1 for i, addr in enumerate(editor.RAW_WIN_COUNTERS["P1"] + editor.RAW_WIN_COUNTERS["P2"])}
    monkeypatch.setattr(editor, "rd32", lambda addr: calls.append(addr) or values.get(addr))

    assert editor.read_raw_win_counts() == {"P1": 2, "P2": 4}
    assert calls == list(editor.RAW_WIN_COUNTERS["P1"] + editor.RAW_WIN_COUNTERS["P2"])


def test_first_to_counts_from_target_start_and_reports_the_reaching_side(monkeypatch):
    from tvcgui.features.overlay import editor

    monkeypatch.setattr(editor, "read_raw_win_counts", lambda: {"P1": 10, "P2": 7})
    monkeypatch.setitem(editor._HUD_EDITOR_RUNTIME_STATE, "first_to_target", None)
    monkeypatch.setitem(editor._HUD_EDITOR_RUNTIME_STATE, "first_to_result", "")
    monkeypatch.setitem(editor._HUD_EDITOR_RUNTIME_STATE, "first_to_winner", None)
    monkeypatch.setitem(editor._HUD_EDITOR_RUNTIME_STATE, "first_to_counts", {"P1": 0, "P2": 0})
    monkeypatch.setitem(editor._HUD_EDITOR_RUNTIME_STATE, "first_to_last_raw", {"P1": None, "P2": None})

    editor.set_first_to_target(3)
    assert editor._HUD_EDITOR_RUNTIME_STATE["first_to_counts"] == {"P1": 0, "P2": 0}
    editor._tick_first_to({"P1": 12, "P2": 7})
    assert editor._HUD_EDITOR_RUNTIME_STATE["first_to_counts"] == {"P1": 2, "P2": 0}
    assert editor._HUD_EDITOR_RUNTIME_STATE["first_to_winner"] is None
    editor._tick_first_to({"P1": 13, "P2": 7})
    assert editor._HUD_EDITOR_RUNTIME_STATE["first_to_winner"] == "P1"
    assert "P1 WON" in editor._HUD_EDITOR_RUNTIME_STATE["first_to_result"]


def test_first_to_marks_same_sample_threshold_as_order_unknown(monkeypatch):
    from tvcgui.features.overlay import editor

    monkeypatch.setattr(editor, "read_raw_win_counts", lambda: {"P1": 4, "P2": 9})
    monkeypatch.setitem(editor._HUD_EDITOR_RUNTIME_STATE, "first_to_target", None)
    monkeypatch.setitem(editor._HUD_EDITOR_RUNTIME_STATE, "first_to_result", "")
    monkeypatch.setitem(editor._HUD_EDITOR_RUNTIME_STATE, "first_to_winner", None)
    monkeypatch.setitem(editor._HUD_EDITOR_RUNTIME_STATE, "first_to_counts", {"P1": 0, "P2": 0})
    monkeypatch.setitem(editor._HUD_EDITOR_RUNTIME_STATE, "first_to_last_raw", {"P1": None, "P2": None})

    editor.set_first_to_target(3)
    editor._tick_first_to({"P1": 7, "P2": 12})
    result = editor._HUD_EDITOR_RUNTIME_STATE["first_to_result"]
    assert editor._HUD_EDITOR_RUNTIME_STATE["first_to_winner"] is None
    assert "winner order is unknown" in result


def test_first_to_score_resets_for_next_match_after_set_winner(monkeypatch):
    from tvcgui.features.overlay import editor

    state = editor._HUD_EDITOR_RUNTIME_STATE
    monkeypatch.setitem(state, "first_to_target", 3)
    monkeypatch.setitem(state, "first_to_counts", {"P1": 3, "P2": 1})
    monkeypatch.setitem(state, "first_to_winner", "P1")
    monkeypatch.setitem(state, "first_to_result", "P1 WON — first to 3.")
    monkeypatch.setitem(state, "first_to_last_raw", {"P1": 3, "P2": 1})
    monkeypatch.setitem(state, "ko_match_counted", True)
    monkeypatch.setitem(state, "ko_prev_team_dead", {"P1": True, "P2": False})
    monkeypatch.setitem(state, "holds", {
        "P1": {"enabled": True, "auto": True, "value": 3, "last_raw": 3},
        "P2": {"enabled": True, "auto": True, "value": 1, "last_raw": 1},
    })
    monkeypatch.setattr(editor, "read_raw_win_counts", lambda: {"P1": 3, "P2": 1})
    monkeypatch.setattr(editor, "is_win_counter_runtime_active", lambda: False)

    live = {slot: {"base": index + 1, "max": 1000, "cur": 1000}
            for index, slot in enumerate(("P1-C1", "P1-C2", "P2-C1", "P2-C2"))}
    editor.tick_hud_editor_state(now=1.0, snaps=live)

    assert state["first_to_counts"] == {"P1": 0, "P2": 0}
    assert state["first_to_winner"] is None
    assert state["first_to_result"] == ""
    assert state["first_to_last_raw"] == {"P1": 3, "P2": 1}
    assert state["holds"]["P1"]["value"] == 0
    assert state["holds"]["P2"]["value"] == 0
    assert state["ko_match_counted"] is False
