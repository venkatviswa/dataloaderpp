# INT-110 red run

`pytest tests/gui/test_prepare_sees_new_tables.py` before the fix (Dec 17):

```
FAILED tests/gui/test_prepare_sees_new_tables.py::test_open_in_prepare_shows_the_table_just_imported
FAILED tests/gui/test_prepare_sees_new_tables.py::test_going_to_prepare_on_the_strip_shows_the_table_just_imported
FAILED tests/gui/test_prepare_sees_new_tables.py::test_a_second_import_keeps_the_table_prepare_has_open
3 failed in 4.13s
```

Each failed on the table picker's count (0, after a working import): Prepare kept the list it read while the
workspace was empty.
