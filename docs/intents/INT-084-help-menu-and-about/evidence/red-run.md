# INT-084 red run

Tests written first, run before the menu existed (Dec 16, 2026). The two that passed check that Linux gets no menu bar and that the window keys still work, which was already true.

```
FAILED tests/gui/test_help_menu.py::test_the_help_button_opens_the_help_menu
FAILED tests/gui/test_help_menu.py::test_f1_and_ctrl_slash_show_the_shortcut_sheet[F1]
FAILED tests/gui/test_help_menu.py::test_f1_and_ctrl_slash_show_the_shortcut_sheet[Ctrl+/]
FAILED tests/gui/test_help_menu.py::test_the_sheet_says_ctrl_is_cmd_on_a_mac_and_lists_the_mouse_too
FAILED tests/gui/test_help_menu.py::test_the_sheet_lists_every_key_the_app_binds_and_no_other
FAILED tests/gui/test_help_menu.py::test_about_shows_the_version_python_qt_license_and_notices
FAILED tests/gui/test_help_menu.py::test_the_notices_cover_every_runtime_library
FAILED tests/gui/test_help_menu.py::test_the_notice_file_and_the_bundled_copy_match
FAILED tests/gui/test_help_menu.py::test_the_user_guide_opens_offline_and_follows_its_own_links
FAILED tests/gui/test_help_menu.py::test_the_bundled_guide_matches_the_docs
FAILED tests/gui/test_help_menu.py::test_report_a_problem_opens_the_issues_page_only_when_clicked
FAILED tests/gui/test_help_menu.py::test_about_settings_and_quit_take_their_mac_places
FAILED tests/gui/test_help_menu.py::test_the_mac_menu_bar_shares_the_window_keys
13 failed, 2 passed in 5.73s
```
