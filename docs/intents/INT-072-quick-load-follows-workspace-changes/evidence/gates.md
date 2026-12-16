# INT-072 gate run

Code in one commit: 59fbd29. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 16, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 5,292 passed, 2 skipped, 5 deselected (10 new). mypy strict on Linux, and with `--platform win32` and `--platform darwin`, all clean. ruff, import contracts, core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI. The eight GUI tests also ran three times in a row, green each time.

Scope check: 13 files changed, 0 out of scope. Secret scan from d47b118: 0 findings.

GitHub Actions: Gate run 49696664334 on c500ff5 (pushed on Venkat's "Yes", Dec 16) green on all five jobs: full gate on Linux, Windows and macOS, headless CLI on Linux and Windows.

No new library, no new icon file. No Salesforce call.

## Done when

- A workspace or environment change during a step is applied when the step ends: `tests/gui/test_quick_load_busy.py::test_a_workspace_change_during_an_import_waits_then_sets_it_aside`, `::test_an_environment_change_during_an_import_applies_after_and_keeps_it`, `::test_a_failed_step_still_applies_the_waiting_change`.
- A stale import or check result is set aside, and approval needs a fresh check: `::test_a_workspace_change_during_the_check_sets_it_aside`, `::test_an_environment_change_during_the_check_needs_a_fresh_check`, `tests/unit/test_ui_quick_load_view.py::test_a_check_set_aside_leaves_no_plan_until_a_fresh_check`; kept when nothing moved: `::test_a_workspace_changed_back_before_the_step_ends_keeps_the_import`, `::test_the_same_environment_during_the_check_keeps_it`.
- A run's outcome is said before Quick Load moves: `::test_a_run_keeps_its_workspace_and_its_outcome_is_said_before_the_move`.
- Red run: `red-run.md`.
