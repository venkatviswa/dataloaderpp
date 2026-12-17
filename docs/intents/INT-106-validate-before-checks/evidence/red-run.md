# INT-106 red run

The tests ran before the change (Dec 17): 7 of 7 failed. The setup boxes had no labels, the mapping box stayed on with nothing saved, the tiles showed a dash, there was no checklist and no Go to Map, and Fix in Prepare showed before a run.

```text
E           AssertionError: valTable
E           assert [] == ['Table']
E             Right contains one more item: 'Table'
E       assert not True
E        +  where True = <built-in method isEnabled of PySide6.QtWidgets.QComboBox object at 0x7fc67e4e7e40>()
E           AssertionError: ready
E           assert not True
E            +  where True = <built-in method isVisible of PySide6.QtWidgets.QLabel object at 0x7fc67dad6580>()
E       AssertionError: valChecklist
E       assert None is not None
E       AssertionError: valStepMapping
E       assert None is not None
E           AssertionError: valFix
E           assert not True
E            +  where True = <built-in method isVisible of PySide6.QtWidgets.QPushButton object at 0x7fc67dae5240>()
E       assert (None is not None)
FAILED tests/gui/test_validate_before_checks.py::test_the_setup_boxes_have_labels
FAILED tests/gui/test_validate_before_checks.py::test_with_no_saved_mapping_the_box_is_off_and_says_so
FAILED tests/gui/test_validate_before_checks.py::test_before_a_run_the_tiles_say_not_checked_yet
FAILED tests/gui/test_validate_before_checks.py::test_before_a_run_a_checklist_says_what_comes_first
FAILED tests/gui/test_validate_before_checks.py::test_once_a_mapping_is_saved_its_step_is_ticked
FAILED tests/gui/test_validate_before_checks.py::test_the_actions_wait_for_a_run_that_finds_issues
FAILED tests/gui/test_validate_before_checks.py::test_go_to_map_opens_the_map_step
7 failed in 1.45s
```
