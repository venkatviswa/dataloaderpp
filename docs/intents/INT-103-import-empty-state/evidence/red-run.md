# INT-103 red run

The tests ran before the change (Dec 17): 5 of 5 failed. There was no drop area, six table tools showed with no table, and the step mark's middle sat 90 px above the middle of the title and the line under it, as on Venkat's screen.

```text
E       AssertionError: importDropArea
E       AssertionError: assert ['searchBox',...repareButton'] == []
E         Left contains 6 more items, first extra item: 'searchBox'
E       AssertionError: chooseFileButton
E       AssertionError: importDropArea
E       assert 90.0 <= 4
E        +  where 90.0 = abs((40.0 - 130.0))
FAILED tests/gui/test_import_empty_state.py::test_the_drop_area_says_how_to_import
FAILED tests/gui/test_import_empty_state.py::test_the_table_tools_wait_for_a_table
FAILED tests/gui/test_import_empty_state.py::test_choose_a_file_adds_a_table_and_the_tools_show
FAILED tests/gui/test_import_empty_state.py::test_a_drop_on_the_drop_area_reaches_the_window
FAILED tests/gui/test_import_empty_state.py::test_the_step_mark_sits_beside_the_title
5 failed in 16.01s
```
