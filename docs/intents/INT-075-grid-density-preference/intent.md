# INT-075: Grid density preference

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** §3.2, STO-03, GUI-01
- **ADRs touched:** none (ADR-0017's preferences file gains one allowlisted key)
- **Size:** about two hours part-time
- **Status:** done (CI run owed)
- **Mockup:** none
- **Screen:** Settings, Appearance card: a Grid rows choice; every data grid in the window; pictures in `evidence/screenshots/`

## Why

The Dec 15 outside review of 19b96a9 (`docs/delivery/review-2026-12-15-execution.md`, finding 7) suggested a compact or comfortable grid density before the MVP design is frozen. The design tokens already carry both row heights (36 and 28 px, `docs/standards/profile-d-desktop.md`: "Offer comfortable and compact row heights from the tokens"), but nothing lets the user pick one. Venkat asked for the review's findings to be built as intents once the existing set was done (Dec 15, 19:48Z), in this order (20:08Z, "Yes, that order").

## Scope

- `core/preferences.py`: `GridDensity` (comfortable, compact) and `grid.density`, comfortable by default. An enum, so STO-03's allowlist still holds; `DLPP_GRID_DENSITY` overrides it for a session (STO-04).
- `ui/design/tokens.py`: `Density` is the core enum; `row_height(density, comfortable)` takes a grid's own comfortable height, and compact is 8 px less (36 to 28, the tokens' gap).
- `ui/components.py`: `set_row_height(view, comfortable)` keeps the grid's comfortable height and sets the height for the window's density; `apply_density(density)` changes every grid at once; `style_table` uses them. Compact never goes below one line of the grid's font plus 8 px, so a bigger text size is not cut.
- Every data grid follows the choice: the Data Explorer, query results, Prepare's preview, Mapping, Validate's affected rows, the Jobs list and a job's rows, Home's recent workspaces and the Load Advisor's advice.
- Tables whose rows hold controls keep their height: the Load Advisor's scenario (spin boxes and pickers) and Quick Load's column mapping (pickers), so a 36 px control is never cut. Prepare's step forms are forms, not grids, and stay as they are.
- `ui/settings_view.py`, `ui/settings_page.py`: Grid rows (Comfortable, Compact) on the Appearance card, with where the value came from, applied at once. Reset preferences brings comfortable back.
- `ui/settings_page.py` applies the saved density when the window opens and after a reset (the shell already syncs the page at both).

## Out of scope

- Column widths and the grid header height.
- Lists and trees that are not grids (the mapping canvas, the environment tree, the query object tree, the steps and issues lists).
- A density per grid.

## Constraints

- No new library. No new icon file. Synthetic data only. No Salesforce call in tests.
- Tests that must not change: `tests/security/`.

## Decisions made before starting

- Venkat: "Some good feedback to break into intents. Once the existing set is done" (Dec 15, 19:48Z); "Yes, that order" (20:08Z).
- Comfortable stays the default, so nothing changes until the user picks Compact.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/preferences.py
- src/dataloaderpp/ui/design/tokens.py
- src/dataloaderpp/ui/components.py
- src/dataloaderpp/ui/settings_view.py
- src/dataloaderpp/ui/settings_page.py
- src/dataloaderpp/ui/data_page.py
- src/dataloaderpp/ui/jobs_page.py
- src/dataloaderpp/ui/advisor_page.py
- src/dataloaderpp/ui/quick_load_page.py
- tests/unit/test_core_preferences.py
- tests/unit/test_ui_design_tokens.py
- tests/unit/test_ui_settings_view.py
- tests/gui/test_grid_density.py
- tests/gui/conftest.py

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_core_preferences.py | `grid.density` is comfortable by default, takes compact, refuses anything else, and `DLPP_GRID_DENSITY` wins for a session | no such setting |
| tests/unit/test_ui_design_tokens.py | compact is 8 px under a grid's comfortable height | `row_height` takes no height |
| tests/unit/test_ui_settings_view.py | the Grid rows choices and their words | no such choices |
| tests/gui/test_grid_density.py | Grid rows on the Appearance card; Compact saves and shrinks every grid at once, a grid made later included; tables with controls keep their height; compact never cuts the text; a variable greys the control; the saved density applies at start; reset brings comfortable back | no Grid rows; every grid keeps its height |

## Done when

- [x] Grid rows (Comfortable, Compact) on the Settings page, saved in preferences.toml
- [x] Every data grid follows it at once; tables with controls keep their height
- [x] Compact never cuts a line of text
- [x] Full gate green (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
