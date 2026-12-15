# INT-077 red run

The new tests run on the working tree before the change, with `ui/settings_view.py` written first (its own tests pass) and no `ShellPresenter.setting`, `set_setting`, `SettingsPage` or `MainWindow(install=...)` yet. The 6 view tests pass; the 2 presenter tests and every page test fail.

```text
ERROR tests/gui/test_settings_page.py::test_the_cards_sit_in_two_columns_and_fold_to_one_when_narrow
ERROR tests/gui/test_settings_page.py::test_the_text_size_saves_and_says_where_it_came_from
ERROR tests/gui/test_settings_page.py::test_the_output_format_saves - TypeErr...
ERROR tests/gui/test_settings_page.py::test_loading_and_install_facts_are_shown
ERROR tests/gui/test_settings_page.py::test_show_folder_opens_the_data_folder
ERROR tests/gui/test_settings_page.py::test_the_existing_controls_keep_their_names
FAILED tests/unit/test_ui_settings_view.py::test_the_presenter_saves_a_setting_and_says_where_it_came_from
FAILED tests/unit/test_ui_settings_view.py::test_a_variable_wins_over_the_saved_value
FAILED tests/gui/test_settings_page.py::test_a_variable_greys_its_control_and_names_itself
3 failed, 6 passed, 6 errors in 0.38s
```
