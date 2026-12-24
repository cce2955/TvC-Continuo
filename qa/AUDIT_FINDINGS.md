# Preliminary audit (Linux Python 3.13.5, pytest 9.0.2)
- Source: supplied main.zip with the user-verified renderer restoration applied. No production code altered.
- Recovered historical test directory: 146 test modules plus two supporting files.
- Combined historical run: 820 passed, 183 failed, 2 skipped, 46 errors (17 collection errors and 29 setup errors); pytest also reported 9 subtests passed. See XML. The source ZIP does not include the complete repository/data, and Pygame is unavailable on this host.
- Fifteen priority files rerun in separate Python processes in disposable copies (see CSV). Scoring, stun, mission and KO assertions still fail. They need semantic review, not automatic production changes. Several KO tests demand old exact instruction packets, which are not necessarily correct current requirements.
- Packaged runner smoke: six modules, 77 passes, two failures, one collection error, expected nonzero exit. The ten restoration tests and 43 added baseline tests passed. Windows-specific guard and full Windows audit remain unvalidated.
- Original tests unchanged; baseline is not a release approval. No GitHub workflow yet.
