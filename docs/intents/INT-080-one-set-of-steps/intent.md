# INT-080: One set of steps

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** §3.2, GUI-01
- **ADRs touched:** none
- **Size:** about half a day part-time
- **Status:** done (CI run owed)
- **Mockup:** the canvas redrawn on Dec 16 (rail and step strip on screens 01, 03 and 06 to 10, and the grid view), approved by Venkat on Dec 16
- **Screen:** the rail, the step strip on every step page, Home's Continue card; pictures in `evidence/screenshots/`

## Why

Venkat's Dec 16 notes (04:10Z): "the logical order of icons in left seems not aligned. Can we hide mask since it's not built yet. Also data icon says coming in 0.2 where as we are already beyond it. Query icon is technically not part of workflow. Just for Adhoc queries I guess ? And one place says prepare and another says data." And (04:14Z): "the wizard that shows when you open workspace shows 5 or 6 steps. It should be consistent with icons in left. Propose something consistent. May be that wizard image can continue to all pages so that we know what step they are on ?"

The rail listed Data, Profile, Query, Prepare, Privacy, Map, Validate, Jobs, Quick Load, Advisor, while Home's steps read Import, Profile, Prepare, Map, Validate, Export or load. The Data and Prepare buttons said they were still coming in 0.2.0, because `_has_page` didn't list them.

## Scope

- `ui/home_view.py`: the last step is Load (was "Export or load"); `STEP_PAGES` names each step's page and is shared by the rail, the strip and Home. Home's button reads Start Import, Resume a step, or Review loads.
- `ui/home_widgets.py`: `StepTracker(clickable=True)` is the step strip. It marks the page shown in bold and underlined, opens a step when you click it or pick it with the arrow keys and Enter, and takes keyboard focus.
- `ui/shell.py`: the rail runs Home, steps 1 Import to 6 Load (each with its number, small, at the bottom right of the icon, and "Step N: name" as its name), a divider, then Quick Load, Query and Advisor, each tooltip saying it isn't a step, and Settings at the bottom. Privacy has no button until 0.5.0. The strip heads the step pages of an open workspace and hides elsewhere and with no workspace open. Built pages no longer say they are still coming.
- `ui/data_page.py`: titled Import when no table is shown. `ui/jobs_page.py`: titled Load.
- `docs/diagrams/mockups/01-workspace-home.md`: the guided start ends with Load.

## Out of scope

- Renaming the page keys (`data`, `jobs`) or any file.
- Wiring Validate's Go to load button.
- Export: Export clean rows stays on Validate.

## Constraints

- No new library. No new icon file. Synthetic data only. No Salesforce call.
- Tests that must not change: `tests/security/`.

## Decisions made before starting

- Venkat: "Yes" (Dec 16, 04:34Z) to the proposal (rail order, Mask hidden, step strip, Data to Import, Jobs to Load). "Update the mockups" (04:38Z): the build held the screens until the canvas was redrawn. "Looks good" (10:57Z): he approved the redrawn canvas, which adds the small number on each step's icon.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/home_view.py
- src/dataloaderpp/ui/home_widgets.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/data_page.py
- src/dataloaderpp/ui/jobs_page.py
- docs/diagrams/mockups/01-workspace-home.md
- tests/gui/test_step_strip.py
- tests/unit/test_ui_home_view.py
- tests/gui/test_query_page.py
- tests/gui/test_rail.py
- tests/gui/test_shell.py
- tests/gui/test_ui_icons.py
- CHANGELOG.md
- BUILD_PLAN.md
- docs/TEST_PLAN.md
- docs/delivery/intent-ledger.md
