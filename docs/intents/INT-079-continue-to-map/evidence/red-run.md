# INT-079 red run

The new tests ran against the source before the change (Dec 16). The presenter had no `map_table_id` or `map_note`, and Prepare had no Continue to Map button, so every one failed.

```text
FAILED tests/unit/test_ui_prepare_view.py::test_continue_to_map_takes_the_table_shown_before_a_replay
FAILED tests/unit/test_ui_prepare_view.py::test_continue_to_map_takes_the_table_replay_all_made
FAILED tests/unit/test_ui_prepare_view.py::test_a_step_changed_after_the_replay_goes_back_to_the_table_shown
FAILED tests/unit/test_ui_prepare_view.py::test_continue_to_map_needs_a_table
FAILED tests/gui/test_continue_to_map.py::test_continue_to_map_sits_beside_replay_all
FAILED tests/gui/test_continue_to_map.py::test_before_a_replay_it_takes_the_table_shown
FAILED tests/gui/test_continue_to_map.py::test_after_replay_all_it_takes_the_new_table
FAILED tests/gui/test_continue_to_map.py::test_without_a_map_page_the_button_is_hidden
8 failed, 28 passed in 2.63s
```
