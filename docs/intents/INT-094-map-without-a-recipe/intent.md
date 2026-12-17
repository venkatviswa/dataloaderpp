# INT-094: Map without a recipe

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** PREP-01, MAP-01, GUI-01, GUI-05
- **ADRs touched:** none
- **Size:** half a day
- **Status:** done
- **Mockup:** none; bug fixes to the step flow drawn in "Step flow (Dec 16)"

## Why

Venkat's hand test, Dec 17. On Prepare with no steps (02:05Z): "If I don't want to do any recipe and just do map it should work right. Map is disabled". Continue to Map stayed off with "Replay all first, so Map gets the prepared rows", though Prepare is optional. Then Map from the step strip (02:06Z): "It doesn't show any fields. Blank. Another bug?" The table box was empty with no label, so the page read as blank although the workspace had one imported table.

## Scope

- `ui/step_flow.py`: on Prepare with no steps, Continue to Map is on and says "Opens Map with the imported table." Steps that haven't been replayed keep today's message.
- `ui/shell.py`: Prepare's page facts carry its step count.
- `ui/mapping_view.py`: when Map shows a workspace with tables and no table chosen, it picks the newest table (the prepared table after Replay all, otherwise the imported one).
- `ui/mapping_page.py`: the table box reads "Table" while empty.

## Out of scope

- The look of the Import screen and the step bar after an import (reviewed with mockups first).

## Constraints

- No new library. Tests that must not change: `tests/security/`.

## Decisions made before starting

- None.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/step_flow.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/mapping_view.py
- src/dataloaderpp/ui/mapping_page.py
- tests/unit/*.py
- tests/gui/*.py
- docs/**

## Departures

- `tests/gui/test_steps_lead_on.py::test_prepare_leads_to_map_with_the_prepared_table` checked that Continue to Map was off on a Prepare page with no steps. It now checks that it is off once a step is applied and not replayed, which is the INT-086 behaviour INT-094 keeps.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_step_flow.py | Prepare with no steps leads on to Map | Continue off |
| tests/unit/test_step_flow.py | Prepare with steps not replayed stays off | (passes; guards INT-086) |
| tests/gui/test_map_without_recipe.py | Prepare's Continue to Map is on with no steps and opens Map on the imported table | Continue off |
| tests/gui/test_map_without_recipe.py | Map opened from the strip picks the workspace's table | No table chosen |
| tests/gui/test_map_without_recipe.py | The empty table box reads "Table" | No placeholder |

## Done when

- [x] Prepare with no steps leads to Map; Map picks the table
- [x] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit

## What changed from the plan

- A step still being drafted in the editor (added, not applied) doesn't count as a step: Continue stays on until Apply puts it in the recipe.
