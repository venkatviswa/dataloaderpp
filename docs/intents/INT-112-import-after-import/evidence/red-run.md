# INT-112 red run

`pytest tests/gui/test_import_after_import.py` before the change (Dec 17):

```
FAILED tests/gui/test_import_after_import.py::test_after_an_import_the_rail_marks_profile
FAILED tests/gui/test_import_after_import.py::test_import_on_the_strip_shows_the_current_file_with_replace
FAILED tests/gui/test_import_after_import.py::test_the_rail_import_button_also_reaches_the_current_file
FAILED tests/gui/test_import_after_import.py::test_replace_this_file_brings_the_new_file_in_and_moves_prepare_to_it
FAILED tests/gui/test_import_after_import.py::test_add_another_table_keeps_its_own_words
5 failed in 2.48s
```

Each failed because the rail kept Import lit after an import and the Data page had no current-file card or Replace action.
