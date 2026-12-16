# INT-084 gate run

Code in one commit: 5b958e6. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 16, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 5,432 passed, 2 skipped, 5 deselected. mypy strict on Linux, and with `--platform win32` and `--platform darwin`, all clean. ruff, import contracts, core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check: 21 files changed, 0 out of scope. Secret scan of 5b958e6: 0 findings.

GitHub Actions: not run yet (each push needs Venkat's yes). Listed on docs/delivery/ci-owed.md.

No new library, no new icon file. No Salesforce call, and no network call unless Report a problem is clicked.

## Checked by

- The Help button's menu and its Mac places: `tests/gui/test_help_menu.py::test_the_help_button_opens_the_help_menu`, `::test_about_settings_and_quit_take_their_mac_places`.
- The key sheet: `::test_f1_and_ctrl_slash_show_the_shortcut_sheet`, `::test_the_sheet_says_ctrl_is_cmd_on_a_mac_and_lists_the_mouse_too`, `::test_the_sheet_lists_every_key_the_app_binds_and_no_other`.
- The guide: `::test_the_user_guide_opens_offline_and_follows_its_own_links`, `::test_the_bundled_guide_matches_the_docs`.
- Report a problem: `::test_report_a_problem_opens_the_issues_page_only_when_clicked`.
- About and the notices: `::test_about_shows_the_version_python_qt_license_and_notices`, `::test_the_notices_cover_every_runtime_library`, `::test_the_notice_file_and_the_bundled_copy_match`.
- Menu bar only on a Mac, sharing the window keys: `::test_the_mac_menu_bar_shares_the_window_keys`, `::test_only_a_mac_gets_a_menu_bar`, `::test_window_keys_still_work_as_actions`; the INT-083 key tests in `tests/gui/test_shortcuts.py` still pass.
- Red run: `red-run.md`. The Mac menu bar is checked here only by building it on Linux; Venkat's look on a Mac is still to come.

## CI

Cleared by Gate run 49812163927 on c603afb, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
