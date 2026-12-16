# INT-083 red run

Tests written first, run before the code changed (Dec 16, 2026). The one that passed checks that no key sends rows or approves a plan, which was already true. The errors are tests that called the shortcut helper before it existed.

```
ERROR tests/gui/test_shortcuts.py::test_each_key_presses_its_button_only_on_its_screen[page_data-addFilterButton-keys0]
ERROR tests/gui/test_shortcuts.py::test_each_key_presses_its_button_only_on_its_screen[page_data-clearFiltersButton-keys1]
ERROR tests/gui/test_shortcuts.py::test_each_key_presses_its_button_only_on_its_screen[page_data-nextButton-keys2]
ERROR tests/gui/test_shortcuts.py::test_each_key_presses_its_button_only_on_its_screen[page_data-prevButton-keys3]
ERROR tests/gui/test_shortcuts.py::test_each_key_presses_its_button_only_on_its_screen[page_prepare-undoButton-keys4]
ERROR tests/gui/test_shortcuts.py::test_each_key_presses_its_button_only_on_its_screen[page_prepare-redoButton-keys5]
ERROR tests/gui/test_shortcuts.py::test_each_key_presses_its_button_only_on_its_screen[page_prepare-applyButton-keys6]
ERROR tests/gui/test_shortcuts.py::test_each_key_presses_its_button_only_on_its_screen[page_prepare-cancelButton-keys7]
ERROR tests/gui/test_shortcuts.py::test_each_key_presses_its_button_only_on_its_screen[page_prepare-saveButton-keys8]
ERROR tests/gui/test_shortcuts.py::test_each_key_presses_its_button_only_on_its_screen[page_map-mapSave-keys9]
ERROR tests/gui/test_shortcuts.py::test_each_key_presses_its_button_only_on_its_screen[page_validate-valRun-keys10]
ERROR tests/gui/test_shortcuts.py::test_each_key_presses_its_button_only_on_its_screen[page_query-runButton-keys11]
ERROR tests/gui/test_shortcuts.py::test_each_key_presses_its_button_only_on_its_screen[page_query-cancelButton-keys12]
ERROR tests/gui/test_shortcuts.py::test_enter_on_a_mapping_row_keeps_the_suggestion
ERROR tests/gui/test_shortcuts.py::test_ctrl_enter_asks_the_advisor
FAILED tests/gui/test_shortcuts.py::test_a_shortcut_presses_its_button_and_names_its_key
FAILED tests/gui/test_shortcuts.py::test_a_hidden_or_disabled_button_ignores_its_key
FAILED tests/gui/test_shortcuts.py::test_a_tooltip_keeps_its_words_and_adds_the_key
FAILED tests/gui/test_shortcuts.py::test_ctrl_and_a_number_opens_that_step
FAILED tests/gui/test_shortcuts.py::test_ctrl_brackets_move_to_the_next_and_previous_step
FAILED tests/gui/test_shortcuts.py::test_ctrl_comma_opens_settings
FAILED tests/gui/test_shortcuts.py::test_the_rail_names_each_key
FAILED tests/gui/test_shortcuts.py::test_ctrl_n_makes_a_new_workspace
FAILED tests/gui/test_shortcuts.py::test_ctrl_i_starts_a_quick_import
FAILED tests/gui/test_shortcuts.py::test_dropping_a_data_file_on_the_window_imports_it
FAILED tests/gui/test_shortcuts.py::test_a_file_that_isnt_data_is_not_taken
FAILED tests/gui/test_shortcuts.py::test_each_screen_button_has_its_keys[page_data-addFilterButton-keys0]
FAILED tests/gui/test_shortcuts.py::test_each_screen_button_has_its_keys[page_data-clearFiltersButton-keys1]
FAILED tests/gui/test_shortcuts.py::test_each_screen_button_has_its_keys[page_data-nextButton-keys2]
FAILED tests/gui/test_shortcuts.py::test_each_screen_button_has_its_keys[page_data-prevButton-keys3]
FAILED tests/gui/test_shortcuts.py::test_each_screen_button_has_its_keys[page_prepare-undoButton-keys4]
FAILED tests/gui/test_shortcuts.py::test_each_screen_button_has_its_keys[page_prepare-redoButton-keys5]
FAILED tests/gui/test_shortcuts.py::test_each_screen_button_has_its_keys[page_prepare-applyButton-keys6]
FAILED tests/gui/test_shortcuts.py::test_each_screen_button_has_its_keys[page_prepare-cancelButton-keys7]
FAILED tests/gui/test_shortcuts.py::test_each_screen_button_has_its_keys[page_prepare-saveButton-keys8]
FAILED tests/gui/test_shortcuts.py::test_each_screen_button_has_its_keys[page_map-mapSave-keys9]
FAILED tests/gui/test_shortcuts.py::test_each_screen_button_has_its_keys[page_validate-valRun-keys10]
FAILED tests/gui/test_shortcuts.py::test_each_screen_button_has_its_keys[page_query-runButton-keys11]
FAILED tests/gui/test_shortcuts.py::test_each_screen_button_has_its_keys[page_query-cancelButton-keys12]
FAILED tests/gui/test_shortcuts.py::test_enter_or_double_click_on_a_job_shows_its_errors
FAILED tests/gui/test_shortcuts.py::test_f5_refreshes_the_load_page
26 failed, 1 passed, 15 errors in 28.57s
```
