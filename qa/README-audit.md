# Historical suite recovery audit

Extract at **TvCGUI-QA repository root** (the folder containing `.git` and `tdp-modules`), not the application folder. Close Dolphin. In the existing Python 3.13 virtual environment, run:

```powershell
python qa/audit_regression.py --workers 4
```

The report archive path is printed at the end. Upload it for triage. Exit code 1 is expected until failures and skips are resolved. No test files are silently skipped; `--suite historical` and `--suite current` allow explicit partial runs. Optional `--only 'test_native*.py'` filters modules for debugging, not release approval. If available, `--dol C:\path\main.dol` includes a private DOL copy; it is not distributed in the report. The report includes test logs, JUnit XML and CSV/JSON status. Logs can include local paths and test data; review before sharing publicly.

The runner copies tracked and nonignored untracked files into temporary directories, separates each module in a new Python process and resets HOME/APPDATA/TEMP for that process. The offline guard substitutes DME and blocks the known ctypes Windows memory entry points; inherited Python child processes receive the guard through PYTHONPATH. It is not a security sandbox against arbitrary native code; keep Dolphin closed. Tests that require a graphical desktop, missing assets, historical research or real emulator access remain explicit blockers/skips, not green. Copying the project for every module costs disk I/O. Large ignored local assets are deliberately not copied. Use fewer workers if needed. Do not commit qa-results/.

Includes the earlier 43 restored baseline test cases as an additive test file. No production source is changed. No historical tests are deleted or weakened. The stable tag remains untouched. Do not merge the QA branch into atlas until behavioral contracts are reviewed.
