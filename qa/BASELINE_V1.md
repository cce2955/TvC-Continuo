# Continuo Windows baseline V1

Current application behavior is accepted by the user as the working baseline. This patch changes **no application source and no historical assertions**. Install in `TvCGUI-Main` on `atlas`, alongside the previously installed `qa/audit_regression.py`. No second worktree.

## Evidence
- `20261209-101646.zip`: Windows Python 3.13.2, 177 modules, 1270 passed, 181 failed, 37 errors, 2 skipped, 5 timed-out modules (no XML for those). All 1490 recorded XML testcase identities are unique within their module; counts match the summary.
- `20261209-101337.zip`: 31 modules, 240 passed, 8 errors, 2 skipped. All 250 XML outcomes and 31 module statuses agree with the corresponding full-run outcomes.
- Known collection errors: missing `atlas`, `atlas_scripts`, `engine_research`, `tvcgui.tests.test_atlas_a44`. The 29 historical runner setup errors refer to a removed runner. Do not reintroduce research modules merely to make these tests collect.
- Examples of outdated expectations: attack actor labels `projectile_native` vs `attack_actor_native`, specific A/B offsets and old fallback labels, exact GUI strings, older source layout, old executable runner files. These are review candidates, not independently confirmed defects or proven obsolete in every case. Scoring and KO failures are also advisory until a real behavioral mismatch is demonstrated.
- User-verified renderer tag: `atlas-renderer-stable-v1` (`123c19d`); historical recovery: `252b718`. The audit was run in a working tree with local settings and additional uncommitted QA files; it is not an exact cryptographic fingerprint of the tag.

## Use (from repository root, with Dolphin closed)

Self-test the gate:

    python -m unittest discover -s qa -p test_baseline_gate.py

Verify the saved Windows report (no tests rerun):

    python qa/baseline_gate.py --report qa-results/20261209-101646.zip

Quick: 21 previously clean current-suite modules, 219 expected passing tests:

    python qa/baseline_gate.py --quick --workers 4

Full: all test files discovered by the original audit runner, all 1270 previously passing identities required:

    python qa/baseline_gate.py --workers 4

The runner produces a fresh audit ZIP and a `.gate.json` comparison. It uses the existing isolated offline worker; this is not a security sandbox. Keep Dolphin closed. Full audit took about 7.5 minutes on the user's machine. Quick still runs the individual module workers, not one shared pytest process.

## Policy
- Missing previously passing tests or modules, changed outcomes from passed, new nonpassing tests and new incomplete modules fail the gate. New passing cases are allowed.
- Existing nonpasses are advisory at their exact recorded identity and outcome. Changed diagnostic text is flagged for review (temporary paths can differ); a changed nonpass outcome is a regression. Previously nonpassing cases that disappear require review; they don't count as passing.
- Existing timeouts are advisory and provide no coverage. A known failure becoming a pass is an improvement candidate. Neither the runner nor the gate automatically edits the baseline.
- Passing the gate is NOT release certification. No automatic approval of new test expectations or source changes. Keep the original stable tag. Review intentional test renames/removals and new behavior before explicitly updating the manifest in a future commit. Passing tests can still enforce implementation details; review their contracts when a deliberate refactor changes them.
- The baseline is Windows-specific. The current runner's known guard is limited; no live emulator, EXE packaging, rollback, or native visual certification is claimed. No GitHub workflow is installed by this patch; configure it only after a fresh local run.

Track `qa/baseline_gate.py`, `qa/test_baseline_gate.py`, `qa/windows_baseline_v1.json`, `qa/BASELINE_V1.md`, and existing audit/worker/guard sources and new test source. Do not track `qa-results/`, `__pycache__/`, or old bulk audit output files. Do not stage unrelated runtime JSON settings. Add `/qa-results/` to the root .gitignore if absent, rather than replacing the existing file.
