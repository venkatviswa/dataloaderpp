# INT-094 red run

The tests ran before the change (Dec 17): 5 failed. The unit tests could not build the page facts with a step count; the GUI tests found Continue to Map off with no steps, Map with no table chosen, and no placeholder.

```text
FAILED tests/gui/test_map_without_recipe.py::test_prepare_with_no_steps_leads_to_map_with_the_imported_table
FAILED tests/gui/test_map_without_recipe.py::test_map_from_the_step_strip_picks_the_workspace_table
FAILED tests/gui/test_map_without_recipe.py::test_an_empty_table_box_reads_table
FAILED tests/unit/test_step_flow.py::test_prepare_with_no_steps_leads_on_with_the_imported_table
FAILED tests/unit/test_step_flow.py::test_prepare_with_steps_not_replayed_stays_off
5 failed, 27 passed in 1.81s
E       TypeError: PageFacts.__init__() got an unexpected keyword argument 'recipe_steps'
```

The GUI test that steps not replayed keep Continue off passed before the change, since Continue was off either way. After the change it failed because it added a draft step without applying it; it was corrected to apply the step, as INT-086's test does.
