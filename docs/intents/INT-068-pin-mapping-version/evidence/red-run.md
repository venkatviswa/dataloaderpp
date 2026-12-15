# INT-068 red run

The six new tests run on the working tree before the change, with only the new error class added so the test files import. All six fail. The page test shows the bug itself: a newer one-field version saved by another window after the page saved its mapping was the one checked, and it blocked.

```text
E       AttributeError: 'QuickCheck' object has no attribute 'mapping_version'   (3 tests)
E       Failed: DID NOT RAISE QuickLoadMappingChangedError                       (2 tests)
E       AssertionError: assert False   (made.checked(...): the newer version was checked)
FAILED tests/unit/test_quick_load_service.py::test_a_check_pins_the_version_it_was_given
FAILED tests/unit/test_quick_load_service.py::test_a_check_with_no_version_names_the_newest_it_used
FAILED tests/unit/test_quick_load_service.py::test_a_mapping_changed_after_the_check_is_refused
FAILED tests/unit/test_quick_load_service.py::test_a_plan_for_another_mapping_hash_is_refused
FAILED tests/unit/test_quick_load_service.py::test_the_frozen_plan_names_the_checked_version
FAILED tests/unit/test_ui_quick_load_view.py::test_the_page_checks_the_version_it_saved
6 failed, 30 passed in 5.24s
```

`tests/unit/test_cli_plan_create_and_run.py::test_create_freezes_the_version_it_saved_from_the_file` passed before the change too (the file was saved and was then the newest), so it stays as a guard.
