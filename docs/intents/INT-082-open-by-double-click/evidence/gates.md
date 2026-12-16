# INT-082 gate run

Code in one commit: 7225f49. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 16, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 5,375 passed, 2 skipped, 5 deselected. mypy strict on Linux, and with `--platform win32` and `--platform darwin`, all clean. ruff, import contracts, core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check: 8 files changed, 0 out of scope. Secret scan from ff58990: 0 findings.

GitHub Actions: not run yet (each push needs Venkat's yes). Listed on docs/delivery/ci-owed.md.

No new library, no new icon file. No Salesforce call.

## Checked by

- Double-click and Enter open a recent workspace: `tests/gui/test_open_by_double_click.py::test_double_clicking_a_recent_row_opens_it`, `::test_enter_on_a_recent_row_opens_it`.
- Double-click and Enter open an unassigned workspace: `::test_double_clicking_an_unassigned_workspace_opens_it`, `::test_enter_on_an_unassigned_workspace_opens_it`.
- The status bar names the workspace opened; the lists say how to open: `::test_opening_says_which_workspace_opened`, `::test_the_lists_say_how_to_open`.
- The Open button still opens: `::test_the_open_button_still_opens`.
- Red run: `red-run.md`.

## CI

Cleared by Gate run 49812163927 on c603afb, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
