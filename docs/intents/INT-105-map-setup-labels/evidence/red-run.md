# INT-105 red run

The tests ran before the change (Dec 17): 5 of 5 failed. The setup boxes had no labels, there was no start panel and no Pick an object button, Match rows on had no placeholder, and the Details panel showed with no object picked.

```text
E           AssertionError: mapTable
E           assert None is not None
E       AssertionError: mapStart
E       assert None is not None
E       AssertionError: mapPickObject
E       assert None is not None
E       AssertionError: assert '' == 'An External ...er the object'
E       assert True is False
E        +  where True = <built-in method isVisible of PySide6.QtWidgets.QFrame object ...>
FAILED tests/gui/test_map_setup.py::test_each_setup_box_has_a_label
FAILED tests/gui/test_map_setup.py::test_with_no_object_the_page_says_where_to_start
FAILED tests/gui/test_map_setup.py::test_pick_an_object_opens_the_object_box
FAILED tests/gui/test_map_setup.py::test_match_rows_on_waits_for_the_object
FAILED tests/gui/test_map_setup.py::test_details_wait_for_an_object
5 failed in 0.65s
```
