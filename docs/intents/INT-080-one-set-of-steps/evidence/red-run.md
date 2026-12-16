# INT-080 red run

Tests written first, run before the code changed (Dec 16, 2026):

```
FAILED tests/gui/test_step_strip.py::test_the_rail_runs_home_then_the_six_steps_then_the_tools
FAILED tests/gui/test_step_strip.py::test_mask_is_hidden_until_it_is_built - ...
FAILED tests/gui/test_step_strip.py::test_each_step_on_the_rail_has_the_strip_name_and_number
FAILED tests/gui/test_step_strip.py::test_the_steps_are_import_to_load - Asse...
FAILED tests/gui/test_step_strip.py::test_no_built_page_says_it_is_still_coming
FAILED tests/gui/test_step_strip.py::test_the_tools_say_they_are_not_steps - ...
FAILED tests/gui/test_step_strip.py::test_the_strip_shows_on_the_steps_and_marks_the_page
FAILED tests/gui/test_step_strip.py::test_the_strip_shows_the_open_workspace_progress
FAILED tests/gui/test_step_strip.py::test_pressing_a_step_on_the_strip_opens_its_page
FAILED tests/gui/test_step_strip.py::test_the_strip_takes_the_keyboard - asse...
FAILED tests/gui/test_step_strip.py::test_the_strip_hides_with_no_workspace_open
FAILED tests/gui/test_step_strip.py::test_the_import_page_is_titled_import - ...
FAILED tests/gui/test_step_strip.py::test_the_load_page_is_titled_load - Asse...
FAILED tests/unit/test_ui_home_view.py::test_the_six_steps_in_order - Asserti...
FAILED tests/unit/test_ui_home_view.py::test_an_empty_workspace_starts_at_import
FAILED tests/unit/test_ui_home_view.py::test_validation_tables_mark_the_workspace_validated
FAILED tests/unit/test_ui_home_view.py::test_a_job_result_completes_the_workspace
FAILED tests/unit/test_ui_home_view.py::test_the_states_are_also_words - Asse...
18 failed, 26 passed in 5.00s

```

## Rail step numbers (after the mockups were approved, Dec 16)

```
FAILED tests/gui/test_step_strip.py::test_each_step_on_the_rail_shows_its_number
1 failed, 13 deselected
```
