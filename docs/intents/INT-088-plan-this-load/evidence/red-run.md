# INT-088 red run

The new tests ran against the code before the change (Dec 16).

`tests/unit/test_plan_this_load.py` could not be collected: Quick Load had no way to start from a validated table.

```text
ERROR tests/unit/test_plan_this_load.py
E   ImportError: cannot import name 'VALIDATED_SOURCE' from 'dataloaderpp.ui.quick_load_view'
```

`tests/unit/test_validation_hand_off.py`: Validate had nothing to hand on.

```text
FAILED tests/unit/test_validation_hand_off.py::test_nothing_is_handed_on_before_the_checks_run
FAILED tests/unit/test_validation_hand_off.py::test_blocked_rows_keep_the_load_at_validate
FAILED tests/unit/test_validation_hand_off.py::test_the_clean_rows_go_on_with_the_checked_mapping_version
3 failed (AttributeError: 'ValidationPresenter' object has no attribute 'hand_off')
```

`tests/gui/test_plan_this_load.py` was written once the panel existed. Its 900 px check came from the first screenshot: after Check and plan the window's minimum height was 1,085 px, so it could not fit a 1440x900 screen. The Load page now scrolls when Plan this load is on it, and the window's minimum height is 273 px.
