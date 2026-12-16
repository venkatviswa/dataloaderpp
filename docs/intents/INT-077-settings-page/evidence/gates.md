# INT-077 gate run

Code in one commit: 5430774. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 15, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 5,268 passed, 2 skipped, 5 deselected (15 new). mypy strict on Linux, and with `--platform win32` and `--platform darwin`, all clean. ruff, import contracts (the window gets its folders from the composition root), core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check: 22 files changed, 0 out of scope. Secret scan from ed8c379: 0 findings.

GitHub Actions: Gate run 49683378870 on 67dc670 (pushed on Venkat's "Yes", Dec 16) green on all five jobs: full gate on Linux, Windows and macOS, headless CLI on Linux and Windows. Run 49678535449 on 4f12b57 had one Settings test fail on Windows and macOS (the two-column check assumed a window wider than those runners' screens); the test was fixed in 67dc670.

No new library, no new icon file. No Salesforce call.

## Done when

- Preferences with their source, in cards across the page: `tests/gui/test_settings_page.py::test_the_cards_sit_in_two_columns_and_fold_to_one_when_narrow`, `::test_the_text_size_saves_and_says_where_it_came_from`, `::test_the_output_format_saves`, `::test_a_variable_greys_its_control_and_names_itself`, `::test_the_existing_controls_keep_their_names`; the words and the presenter: `tests/unit/test_ui_settings_view.py`.
- Loading facts and install details read-only: `tests/unit/test_ui_settings_view.py::test_loading_facts_come_from_the_rules_the_loader_uses`, `::test_workspace_facts`, `::test_install_facts_name_the_folders_or_say_not_known`; the page: `tests/gui/test_settings_page.py::test_loading_and_install_facts_are_shown`, `::test_show_folder_opens_the_data_folder`.
- Red run: `red-run.md`. Screens: `screenshots/`.
