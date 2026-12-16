# INT-086 red run

`tests/gui/test_steps_lead_on.py` ran against the window before the shell change (Dec 16). The window had no step footer and no gap note, so every test failed.

```text
FAILED tests/gui/test_steps_lead_on.py::test_one_continue_sits_in_the_footer_under_every_step_page
FAILED tests/gui/test_steps_lead_on.py::test_the_footer_hides_off_the_steps
FAILED tests/gui/test_steps_lead_on.py::test_load_has_no_continue - assert No...
FAILED tests/gui/test_steps_lead_on.py::test_import_leads_to_profile_once_a_table_is_in
FAILED tests/gui/test_steps_lead_on.py::test_continue_is_off_with_the_reason_beside_it
FAILED tests/gui/test_steps_lead_on.py::test_prepare_leads_to_map_with_the_prepared_table
FAILED tests/gui/test_steps_lead_on.py::test_map_stays_off_until_a_mapping_is_saved
FAILED tests/gui/test_steps_lead_on.py::test_validate_opened_early_names_the_missing_mapping
FAILED tests/gui/test_steps_lead_on.py::test_a_step_with_nothing_missing_shows_no_note
FAILED tests/gui/test_steps_lead_on.py::test_with_no_table_every_later_step_still_opens_and_says_so
10 failed in 5.44s
```

`tests/unit/test_step_flow.py` was written together with `ui/step_flow.py`, the new Qt-free module it covers, so it has no separate red run.
