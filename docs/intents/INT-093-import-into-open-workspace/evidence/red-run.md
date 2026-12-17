# INT-093 red run

The GUI tests ran before the change (Dec 17): 7 failed and 3 passed. The three that passed guard behaviour that stays: a refused file adds nothing, Ctrl+I with no workspace open makes one, and Home's Quick import card makes one.

```text
FAILED tests/gui/test_import_into_workspace.py::test_the_import_page_has_an_import_file_button
FAILED tests/gui/test_import_into_workspace.py::test_the_table_chooser_hides_while_there_are_no_tables
FAILED tests/gui/test_import_into_workspace.py::test_the_button_adds_the_file_to_the_open_workspace
FAILED tests/gui/test_import_into_workspace.py::test_ctrl_i_adds_the_file_to_the_open_workspace
FAILED tests/gui/test_import_into_workspace.py::test_a_dropped_file_goes_into_the_open_workspace
FAILED tests/gui/test_import_into_workspace.py::test_a_csv_that_isnt_utf8_asks_and_goes_into_the_open_workspace
FAILED tests/gui/test_import_into_workspace.py::test_the_presenter_refuses_with_no_workspace_open
E   AttributeError: 'ShellPresenter' object has no attribute 'import_into_open'
7 failed, 3 passed in 7.00s
```
