from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def test_focus_request_is_non_destructive_and_platform_gated(monkeypatch):
    from tvcgui.platform import dolphin

    monkeypatch.setattr(dolphin, "_IS_WINDOWS", False)
    result = dolphin.focus_process_window(1234, 10.0)
    assert result["ok"] is False
    assert result["pid"] == 1234
    assert "Windows" in result["reason"]


def test_status_distinguishes_verified_mem2_process_from_other_instances():
    from tvcgui.ui.overseer import _format_state_text

    text = _format_state_text({
        "hooked": True,
        "dolphin": {
            "mem2_latched": True,
            "mem2_pid": 200,
            "candidates": [
                {"pid": 200, "path": "Dolphin-good.exe"},
                {"pid": 100, "path": "Dolphin-other.exe"},
            ],
        },
    })
    assert "close all but the intended instance" in text
    assert "PID 200: Dolphin-good.exe [TvC memory anchor verified]" in text
    assert "PID 100: Dolphin-other.exe [TvC not verified for this PID]" in text
