from __future__ import annotations

import threading

from tvcgui.features.frame_data import profile_store
from tvcgui.features.overlay import manager
from tvcgui.features.overlay import editor
from tvcgui.tools.scanners import normal_scan_worker, normal_scanner
import pickle


def test_profile_loader_uses_valid_shard_without_reading_legacy(monkeypatch, tmp_path):
    writable = tmp_path / "writable"
    bundled = tmp_path / "bundled"
    writable.mkdir()
    bundled.mkdir()
    expected = {"version": 9, "moves": [{"id": 1}]}
    calls = []

    def read_shard(path, _version):
        calls.append(path)
        return expected if str(path).startswith(str(writable)) else None

    monkeypatch.setattr(profile_store, "_read_shard", read_shard)
    monkeypatch.setattr(
        profile_store,
        "migrate_writable_legacy_if_needed",
        lambda **_kwargs: (_ for _ in ()).throw(AssertionError("legacy migration should be skipped")),
    )

    loaded = profile_store.load_frame_data_profile(
        "id_02_test",
        expected_version=9,
        writable_directory=str(writable),
        bundled_directory=str(bundled),
        writable_legacy_file=str(tmp_path / "legacy.json"),
        bundled_legacy_file=str(tmp_path / "bundled-legacy.json"),
    )

    assert loaded == expected
    assert len(calls) == 1


def test_overlay_timing_index_rebuilds_only_for_new_scan_snapshot(monkeypatch):
    calls = []
    monkeypatch.setattr(manager, "_frame_data_timing_cache_from_scan", lambda rows: calls.append(rows) or {})
    instance = manager.HudOverlayManager.__new__(manager.HudOverlayManager)
    instance._fd_timing_scan_source = None
    instance._scan_rows_by_slot = {}
    instance._scan_moves_by_slot_action = {}
    instance._realtime_fd_timing_by_slot = {}
    instance._input_bridge_condition = threading.Condition()

    scan = [{"slot_label": "P1-C1", "moves": [{"id": 7}]}]
    instance._refresh_realtime_fd_timing(scan)
    instance._refresh_realtime_fd_timing(scan)
    assert len(calls) == 1
    assert instance._scan_moves_by_slot_action["P1-C1"][7]["id"] == 7

    replacement = [{"slot_label": "P1-C1", "moves": []}]
    instance._refresh_realtime_fd_timing(replacement)
    assert len(calls) == 2


def test_win_score_and_first_to_increment_on_team_ko_without_raw_double_count(monkeypatch):
    raw = {"P1": 0, "P2": 0}
    monkeypatch.setattr(editor, "read_raw_win_counts", lambda: dict(raw))
    monkeypatch.setattr(editor, "is_win_counter_runtime_active", lambda: False)
    state = editor._HUD_EDITOR_RUNTIME_STATE
    state.update({
        "first_to_target": 3,
        "first_to_winner": None,
        "first_to_result": "",
        "first_to_counts": {"P1": 0, "P2": 0},
        "first_to_last_raw": dict(raw),
        "ko_prev_team_dead": {"P1": None, "P2": None},
        "ko_raw_reconcile": {"P1": 0, "P2": 0},
        "ko_match_counted": False,
        "holds": {
            "P1": {"enabled": True, "auto": True, "value": 0, "last_raw": 0},
            "P2": {"enabled": True, "auto": True, "value": 0, "last_raw": 0},
        },
    })

    snapshots = {
        "P1-C1": {"base": 1, "max": 100, "cur": 100, "mv_label": "Idle"},
        "P1-C2": {"base": 2, "max": 100, "cur": 100, "mv_label": "Idle"},
        "P2-C1": {"base": 3, "max": 100, "cur": 100, "mv_label": "Idle"},
        "P2-C2": {"base": 4, "max": 100, "cur": 100, "mv_label": "Idle"},
    }
    editor.tick_hud_editor_state(now=1.0, snaps=snapshots)
    snapshots["P1-C1"].update(cur=0, mv_label="KO")
    snapshots["P1-C2"].update(cur=0, mv_label="KO")
    editor.tick_hud_editor_state(now=1.1, snaps=snapshots)

    assert state["holds"]["P2"]["value"] == 1
    assert state["first_to_counts"] == {"P1": 0, "P2": 1}

    # The delayed native counter edge reports the same KO later; reconcile it
    # against the already-counted immediate event.
    raw["P2"] = 1
    editor.tick_hud_editor_state(now=1.2, snaps=snapshots)
    assert state["holds"]["P2"]["value"] == 1
    assert state["first_to_counts"] == {"P1": 0, "P2": 1}


def test_isolated_workbench_never_starts_its_own_dolphin_scan(monkeypatch, tmp_path):
    snapshot = [{"slot_label": "P1-C1", "char_name": "Ryu", "moves": []}]
    rich = [{"slot_label": "P1-C1", "char_name": "Ryu", "moves": [{"id": 1}]}]
    monkeypatch.setattr(normal_scanner, "load_workbench_from_snapshot", lambda *_a, **_k: rich)
    monkeypatch.setattr(
        normal_scanner,
        "scan_once",
        lambda **_kwargs: (_ for _ in ()).throw(AssertionError("child must not read Dolphin memory")),
    )
    compact_path = tmp_path / "compact.pkl"
    rich_path = tmp_path / "rich.pkl"
    error_path = tmp_path / "error.txt"

    normal_scan_worker._scan_process_entry(
        "workbench",
        {"snapshot": snapshot, "workbench_slot": "P1-C1"},
        str(compact_path),
        str(rich_path),
        str(error_path),
        True,
    )

    assert pickle.loads(compact_path.read_bytes()) == snapshot
    assert pickle.loads(rich_path.read_bytes()) == rich
    assert not error_path.exists()
