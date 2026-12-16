# INT-072 red run

The GUI tests ran with the new messages and presenter members in `ui/quick_load_view.py` (so the module imports) and the old `ui/quick_load_page.py`, which drops a change made while busy. The two that pass check behaviour that was already right (a change made back before the step ends, and the same environment during the check). The unit tests ran before any source change.

```text
FAILED tests/gui/test_quick_load_busy.py::test_a_workspace_change_during_an_import_waits_then_sets_it_aside
FAILED tests/gui/test_quick_load_busy.py::test_an_environment_change_during_an_import_applies_after_and_keeps_it
FAILED tests/gui/test_quick_load_busy.py::test_an_environment_change_during_the_check_needs_a_fresh_check
FAILED tests/gui/test_quick_load_busy.py::test_a_workspace_change_during_the_check_sets_it_aside
FAILED tests/gui/test_quick_load_busy.py::test_a_run_keeps_its_workspace_and_its_outcome_is_said_before_the_move
FAILED tests/gui/test_quick_load_busy.py::test_a_failed_step_still_applies_the_waiting_change
6 failed, 2 passed in 3.59s
tests/unit/test_ui_quick_load_view.py:456: AttributeError
FAILED tests/unit/test_ui_quick_load_view.py::test_the_open_workspace_and_the_loads_environment
FAILED tests/unit/test_ui_quick_load_view.py::test_a_check_set_aside_leaves_no_plan_until_a_fresh_check
2 failed, 19 passed in 8.14s
```
