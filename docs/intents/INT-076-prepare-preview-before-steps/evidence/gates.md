# INT-076 gate run

Code in one commit: 812abac. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 15, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 5,253 passed, 2 skipped, 5 deselected (9 new). mypy strict on Linux, and with `--platform win32` and `--platform darwin`, all clean. ruff, import contracts, core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check: 22 files changed, 0 out of scope. Secret scan from 7814b49: 0 findings.

GitHub Actions: Gate run 49683378870 on 67dc670 (pushed on Venkat's "Yes", Dec 16) green on all five jobs: full gate on Linux, Windows and macOS, headless CLI on Linux and Windows. Run 49678535449 on 4f12b57 had one Settings test fail on Windows and macOS (the two-column check assumed a window wider than those runners' screens); the test was fixed in 67dc670.

No new library. No Salesforce call.

## Done when

- Rows before any step: `tests/unit/test_ui_prepare_view.py::test_with_no_steps_the_preview_shows_the_tables_rows`, `tests/unit/test_recipe_service_preview.py::test_a_sample_shows_the_first_rows_numbered_and_stores_nothing`, `::test_a_sample_keeps_to_the_clients_scope`, `tests/unit/test_core_prepare.py::test_a_table_sample_needs_one_cell_per_column`; the page: `tests/gui/test_prepare_page.py::test_with_no_steps_the_preview_shows_the_tables_rows`.
- Removed spaces visible: `tests/unit/test_ui_prepare_view.py::test_a_trim_shows_the_spaces_it_removed`, `::test_a_change_that_is_more_than_spaces_is_not_marked`, `::test_visible_spaces_marks_spaces_and_tabs`; the page: `tests/gui/test_prepare_page.py::test_a_trim_marks_the_spaces_it_removed`.
- Red run: `red-run.md`. Screens: `screenshots/`.
