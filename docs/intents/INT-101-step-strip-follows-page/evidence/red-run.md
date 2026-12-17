# INT-101 red run

The tests ran before the change (Dec 17): 3 of 4 failed. After an import, and on Import with a table open, the strip said Import; Profile with no table showed the import screen under a Profile "here". The case that passed was Import with no table, which should not change.

```text
FAILED tests/gui/test_strip_follows_page.py::test_with_no_table_the_data_page_marks_import[profile]
FAILED tests/gui/test_strip_follows_page.py::test_after_an_import_the_page_marks_profile
FAILED tests/gui/test_strip_follows_page.py::test_import_on_the_rail_with_a_table_open_marks_profile
3 failed, 1 passed in 1.10s
```
