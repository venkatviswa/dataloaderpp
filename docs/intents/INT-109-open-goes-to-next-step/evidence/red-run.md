# INT-109 red run

Run on Dec 17 before the change, on the build branch after 6baea69.

`tests/unit/test_open_words.py`: collection error, `ImportError: cannot import name 'open_label' from 'dataloaderpp.ui.home_view'`.

`tests/gui/test_open_goes_to_next_step.py`:

```
FAILED tests/gui/test_open_goes_to_next_step.py::test_double_clicking_the_open_workspace_goes_to_its_next_step
FAILED tests/gui/test_open_goes_to_next_step.py::test_enter_on_another_workspace_opens_it_at_its_next_step
FAILED tests/gui/test_open_goes_to_next_step.py::test_the_open_workspaces_button_says_continue_and_goes_there
FAILED tests/gui/test_open_goes_to_next_step.py::test_another_workspaces_button_says_open
FAILED tests/gui/test_open_goes_to_next_step.py::test_a_new_workspace_lands_on_import
FAILED tests/gui/test_open_goes_to_next_step.py::test_the_lists_say_opening_goes_to_the_next_step
6 failed in 5.12s
```

The first one shows the bug from the hand test: the window stays on Home when the open workspace's row is double-clicked.
