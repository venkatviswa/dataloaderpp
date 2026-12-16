# INT-085 gate run

Code in one commit: 041bc21. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 16, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 5,447 passed, 2 skipped, 5 deselected. mypy strict on Linux, and with `--platform win32` and `--platform darwin`, all clean. ruff, import contracts, core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check: 13 files changed, 0 out of scope. Secret scan of 041bc21: 0 findings.

GitHub Actions: not run yet (each push needs Venkat's yes). Listed on docs/delivery/ci-owed.md.

No new library, no new icon file. Synthetic data only. No Salesforce call.

## Checked by

- The choices are the CLI's encodings, cp1252 first: `tests/gui/test_encoding_picker.py::test_the_choices_are_the_encodings_the_cli_reads`.
- The preview: `::test_the_preview_shows_the_first_lines_as_each_encoding_reads_them`, `::test_the_preview_reads_a_few_lines_only`.
- Refused before a workspace is made, and a wrong pick leaves none: `::test_a_file_that_isnt_utf8_is_refused_before_a_workspace_is_made`, `::test_a_wrong_pick_is_refused_and_leaves_no_workspace`.
- The pick imports the file: `::test_the_picked_encoding_imports_the_file`.
- The dialog: `::test_the_dialog_opens_on_windows_and_shows_the_file`, `::test_changing_the_encoding_redraws_the_preview`, `::test_the_dialog_says_import_and_cancel`.
- The window: `::test_a_file_that_isnt_utf8_asks_for_its_encoding_and_imports`, `::test_a_utf8_file_never_asks`, `::test_cancelling_the_picker_imports_nothing`, `::test_a_wrong_pick_asks_again_with_the_reason`; the quick import tests in `tests/gui/test_home.py` and `tests/unit/test_ui_home_presenter.py` still pass.
- Red run: `red-run.md`. The picker was drawn offscreen on Linux and looked right; Venkat's look in his hand test is still to come.

## CI

Cleared by Gate run 49827019117 on 7f75b3a, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
