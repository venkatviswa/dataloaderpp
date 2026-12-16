# INT-079 gate run

Code in one commit: 0489591. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 16, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 5,347 passed, 2 skipped, 5 deselected. mypy strict on Linux, and with `--platform win32` and `--platform darwin`, all clean. ruff, import contracts, core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check: 17 files changed, 0 out of scope. Secret scan from fd0703f: 0 findings.

GitHub Actions: not run yet (each push needs Venkat's yes). Listed on docs/delivery/ci-owed.md.

No new library, no new icon file (the button uses the bundled `arrow-right` icon). No Salesforce call.

## Done when

- Continue to Map sits beside Replay all: `tests/gui/test_continue_to_map.py::test_continue_to_map_sits_beside_replay_all`.
- Before a replay it opens Map with the table shown; after Replay all with the table it made; a step changed since goes back to the table shown: `::test_before_a_replay_it_takes_the_table_shown`, `::test_after_replay_all_it_takes_the_new_table`, and in `tests/unit/test_ui_prepare_view.py` `::test_continue_to_map_takes_the_table_shown_before_a_replay`, `::test_continue_to_map_takes_the_table_replay_all_made`, `::test_a_step_changed_after_the_replay_goes_back_to_the_table_shown` and `::test_continue_to_map_needs_a_table`.
- Hidden when the window has no Map page: `tests/gui/test_continue_to_map.py::test_without_a_map_page_the_button_is_hidden`.
- Red run: `red-run.md`. Screenshots at 1440x900 in `screenshots/`.

## CI

Cleared by Gate run 49791382967 on ff58990, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
