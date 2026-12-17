# INT-115 red run

`pytest tests/unit/test_last_client.py tests/gui/test_start_client.py tests/gui/test_home_client_picker.py` before the change (Dec 17):

```
FAILED tests/unit/test_last_client.py::test_app_settings_has_a_last_client_column
FAILED tests/unit/test_last_client.py::test_nothing_is_remembered_at_first
FAILED tests/unit/test_last_client.py::test_a_client_pick_survives_reopening
FAILED tests/unit/test_last_client.py::test_unassigned_is_remembered_as_an_empty_key
FAILED tests/unit/test_last_client.py::test_an_unknown_client_is_refused
FAILED tests/unit/test_last_client.py::test_the_store_refuses_anything_but_a_client_id
FAILED tests/gui/test_start_client.py::test_with_nothing_remembered_it_starts_on_the_first_client
FAILED tests/gui/test_start_client.py::test_it_starts_on_the_client_picked_last
FAILED tests/gui/test_start_client.py::test_unassigned_picked_last_starts_on_unassigned
FAILED tests/gui/test_start_client.py::test_an_archived_client_falls_back_to_the_first
FAILED tests/gui/test_home_client_picker.py::test_home_has_a_picker_with_each_active_client
FAILED tests/gui/test_home_client_picker.py::test_picking_a_client_switches_home_and_the_tree
FAILED tests/gui/test_home_client_picker.py::test_picking_in_the_tree_moves_the_picker
FAILED tests/gui/test_home_client_picker.py::test_a_pick_is_remembered
FAILED tests/gui/test_home_client_picker.py::test_add_client_from_the_picker_adds_and_picks_it
FAILED tests/gui/test_home_client_picker.py::test_a_cancelled_add_client_keeps_the_pick
16 failed in 2.90s
```

The registry was at schema version 6 with no `last_client`, the presenter had no `start_client`, and Home had no `homeClientPicker`. The version 6 upgrade test was added after the change, as a guard.
