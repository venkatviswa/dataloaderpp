# INT-083 gate run

Code in one commit: 0c17e43. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 16, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 5,417 passed, 2 skipped, 5 deselected. mypy strict on Linux, and with `--platform win32` and `--platform darwin`, all clean. ruff, import contracts, core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check: 17 files changed, 0 out of scope. Secret scan of 0c17e43: 0 findings.

GitHub Actions: not run yet (each push needs Venkat's yes). Listed on docs/delivery/ci-owed.md.

No new library, no new icon file. No Salesforce call.

## Checked by

- The window-wide keys: `tests/gui/test_shortcuts.py::test_ctrl_and_a_number_opens_that_step`, `::test_ctrl_brackets_move_to_the_next_and_previous_step`, `::test_ctrl_comma_opens_settings`, `::test_ctrl_n_makes_a_new_workspace`, `::test_ctrl_i_starts_a_quick_import`, `::test_the_rail_names_each_key`.
- Each screen's keys, only on that screen: `::test_each_screen_button_has_its_keys`, `::test_each_key_presses_its_button_only_on_its_screen`, `::test_enter_on_a_mapping_row_keeps_the_suggestion`, `::test_ctrl_enter_asks_the_advisor`, `::test_enter_or_double_click_on_a_job_shows_its_errors`, `::test_f5_refreshes_the_load_page`.
- Hidden or disabled buttons ignore their keys; tooltips keep their words and the key: `::test_a_hidden_or_disabled_button_ignores_its_key`, `::test_a_tooltip_keeps_its_words_and_adds_the_key`.
- Dropping a file: `::test_dropping_a_data_file_on_the_window_imports_it`, `::test_a_file_that_isnt_data_is_not_taken`.
- No key sends rows or approves: `::test_no_key_sends_rows_or_approves`.
- Red run: `red-run.md`. Venkat's own try of the keys on a Mac and on Windows is still to come.

## CI

Cleared by Gate run 49812163927 on c603afb, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
