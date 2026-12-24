"""Fresh Python process per test module; not an application entry point."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent / "offline_guard"))
import continuo_offline_guard
import dolphin_memory_engine as dme
if not getattr(dme, '__offline_qa__', False):
    raise SystemExit('Offline guard failed to initialize; refusing to run tests')
sys.path.insert(0, str(Path.cwd()))
import pytest
raise SystemExit(pytest.main(sys.argv[1:]))
