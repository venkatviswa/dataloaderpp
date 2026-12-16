# INT-086 gate run

Code in one commit: 53adc8c. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 16, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 5,481 passed, 2 skipped, 5 deselected. mypy strict on Linux, and with `--platform win32` and `--platform darwin`, all clean. ruff, import contracts, core branch coverage, the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI. After the gate run, the help copy of FEATURES.md and two lines of `scripts/ui_screenshots.py` changed; ruff, mypy and `tests/gui/test_help_menu.py` were run again and passed.

Scope check: 29 files changed, 0 out of scope. Secret scan of 53adc8c: 0 findings.

GitHub Actions: not run yet (each push needs Venkat's yes). Listed on docs/delivery/ci-owed.md.

No new library, no new icon file. Synthetic data only. No Salesforce call. No key or button sends rows or approves a load (`tests/gui/test_shortcuts.py::test_no_key_sends_rows_or_approves` now guards `stepContinue`).

## Checked by

- Each step leads to the next; Load has none: `tests/unit/test_step_flow.py::test_each_step_leads_to_the_next_and_load_is_last`, `tests/gui/test_steps_lead_on.py::test_load_has_no_continue`.
- Off with one line until done, on once done or skipped: `test_step_flow.py::test_continue_is_off_with_one_line_until_the_step_is_done`, `::test_continue_is_on_once_the_step_is_done`, `::test_a_step_skipped_on_the_way_still_leads_on`.
- Map and Validate: `::test_map_stays_off_while_the_mapping_has_unsaved_changes`, `::test_map_says_how_many_columns_still_need_review`, `::test_validate_leads_on_only_when_no_row_is_blocked`.
- One footer in one place, hidden off the steps: `test_steps_lead_on.py::test_one_continue_sits_in_the_footer_under_every_step_page`, `::test_the_footer_hides_off_the_steps`.
- Import to Profile, Prepare to Map with the prepared table: `::test_import_leads_to_profile_once_a_table_is_in`, `::test_prepare_leads_to_map_with_the_prepared_table`, `tests/gui/test_continue_to_map.py::test_after_replay_all_it_takes_the_new_table`.
- A step opened early: `::test_validate_opened_early_names_the_missing_mapping`, `::test_with_no_table_every_later_step_still_opens_and_says_so`, `::test_a_step_with_nothing_missing_shows_no_note`.
- Red run: `red-run.md`. Prepare, Map and Validate were drawn offscreen on Linux and looked right against mockup boards 11 to 14; Venkat's look in his hand test is still to come.
