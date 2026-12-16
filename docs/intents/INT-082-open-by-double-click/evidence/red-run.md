# INT-082 red run

Tests written first, run before the code changed (Dec 16, 2026). The two that passed already worked: a double-click on a recent row (INT-012) and the Open button.

```
FAILED tests/gui/test_open_by_double_click.py::test_enter_on_a_recent_row_opens_it
FAILED tests/gui/test_open_by_double_click.py::test_double_clicking_an_unassigned_workspace_opens_it
FAILED tests/gui/test_open_by_double_click.py::test_enter_on_an_unassigned_workspace_opens_it
FAILED tests/gui/test_open_by_double_click.py::test_opening_says_which_workspace_opened
FAILED tests/gui/test_open_by_double_click.py::test_the_lists_say_how_to_open
5 failed, 2 passed in 12.99s
```
