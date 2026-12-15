# INT-076 red run

The new tests run on the working tree before the change, with only the new contracts (`TableSample`, `SampleRow`) and empty stubs for `table_sample`, `SPACES_NOTE` and `visible_spaces` so the test files import. The contract test passes; the other 8 fail.

```text
FAILED tests/unit/test_recipe_service_preview.py::test_a_sample_shows_the_first_rows_numbered_and_stores_nothing
FAILED tests/unit/test_recipe_service_preview.py::test_a_sample_keeps_to_the_clients_scope
FAILED tests/unit/test_ui_prepare_view.py::test_with_no_steps_the_preview_shows_the_tables_rows
FAILED tests/unit/test_ui_prepare_view.py::test_a_trim_shows_the_spaces_it_removed
FAILED tests/unit/test_ui_prepare_view.py::test_a_change_that_is_more_than_spaces_is_not_marked
FAILED tests/unit/test_ui_prepare_view.py::test_visible_spaces_marks_spaces_and_tabs
FAILED tests/gui/test_prepare_page.py::test_with_no_steps_the_preview_shows_the_tables_rows
FAILED tests/gui/test_prepare_page.py::test_a_trim_marks_the_spaces_it_removed
8 failed, 50 passed in 9.30s
```
