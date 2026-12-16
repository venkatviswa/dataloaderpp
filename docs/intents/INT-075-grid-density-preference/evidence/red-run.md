# INT-075 red run

The new tests ran before the change, in two steps: first against the old source, then with
only `GridDensity` added to `core/preferences.py`, so the GUI tests could be collected.

Unit tests, against the old source (`grid.density` is not a setting yet, so `with_setting`
refuses the key):

```text
FAILED tests/unit/test_core_preferences.py::test_grid_density_is_comfortable_by_default_and_takes_compact
FAILED tests/unit/test_core_preferences.py::test_grid_density_refuses_anything_else[dense]
FAILED tests/unit/test_core_preferences.py::test_grid_density_refuses_anything_else[]
FAILED tests/unit/test_core_preferences.py::test_grid_density_refuses_anything_else[1]
FAILED tests/unit/test_core_preferences.py::test_grid_density_refuses_anything_else[True]
FAILED tests/unit/test_core_preferences.py::test_a_variable_sets_the_grid_density_for_a_session
FAILED tests/unit/test_ui_design_tokens.py::test_compact_is_eight_pixels_under_a_grids_own_height
FAILED tests/unit/test_ui_settings_view.py::test_grid_rows_offer_comfortable_then_compact
8 failed, 49 passed in 0.71s
```

GUI tests, with `GridDensity` alone in place (no Grid rows on Settings, no `apply_density`,
every grid at its fixed height):

```text
FAILED tests/gui/test_grid_density.py::test_grid_rows_sit_on_the_appearance_card
FAILED tests/gui/test_grid_density.py::test_compact_saves_and_shrinks_every_grid_at_once
FAILED tests/gui/test_grid_density.py::test_a_grid_made_later_follows_the_choice
FAILED tests/gui/test_grid_density.py::test_tables_with_controls_keep_their_height
FAILED tests/gui/test_grid_density.py::test_quick_load_mapping_keeps_its_height
FAILED tests/gui/test_grid_density.py::test_the_jobs_grids_follow_the_choice
FAILED tests/gui/test_grid_density.py::test_compact_never_cuts_a_line_of_text
FAILED tests/gui/test_grid_density.py::test_a_variable_greys_grid_rows_and_applies_at_start
FAILED tests/gui/test_grid_density.py::test_the_saved_density_applies_when_the_window_opens
FAILED tests/gui/test_grid_density.py::test_reset_brings_comfortable_back - A...
10 failed, 1 passed in 6.79s
```

The one that passed, `test_every_data_grid_is_comfortable_by_default`, guards the default:
every grid keeps the height it had before.
