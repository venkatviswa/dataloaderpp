# INT-083: Keyboard and mouse shortcuts on every screen

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** GUI-01, GUI-05
- **ADRs touched:** none
- **Size:** about half a day
- **Status:** done (CI run owed)
- **Mockup:** none

## Why

Venkat, Dec 16 (12:01Z): "Same way let's figure out easy keyboard / mouse short cuts in each screen and recommend". The list was proposed to him, and he said yes at 12:17Z ("Sure let's do that").

## Scope

Ctrl is Cmd on a Mac; Qt does that by itself. Every key is named in its button's tooltip, and the tooltip keeps the key when a page changes its words later.

- Every page: Ctrl+0 Home, Ctrl+1 to Ctrl+6 the six steps (Import, Profile, Prepare, Map, Validate, Load), Ctrl+] and Ctrl+[ the next and previous step, Ctrl+, Settings, Ctrl+N a new workspace, Ctrl+I the quick offline import (it asks for a client first when none is picked).
- Drag a CSV, XLSX or Parquet file onto the window to quick-import it. Other files are not taken.
- Import: Ctrl+F add a filter, Esc clear the filters, Ctrl+PgDown and Ctrl+PgUp the next and previous page of rows.
- Prepare: Ctrl+Z undo, Ctrl+Shift+Z redo, Ctrl+Enter apply, Esc cancel, Ctrl+S save the recipe.
- Map: Ctrl+S save the mapping, Enter on a source row keeps the suggestion.
- Validate: F5 runs the checks again.
- Load: Enter or a double-click on a job shows its errors, F5 refreshes the list.
- Query: Ctrl+Enter runs the query, Esc cancels it.
- Advisor: Ctrl+Enter asks for advice.

## Out of scope

- Any key that sends rows, approves a plan, retries or cancels a job, or drafts a plan. Those stay a deliberate click and, where the spec asks, a typed phrase (§11.4). A test checks that none of those buttons has a key.
- A page that lists all the keys inside the app.
- Keys the user can change.

## Constraints

- No new library. No new icon file. Synthetic data only. No Salesforce call.
- Tests that must not change: `tests/security/`.

## Decisions made before starting

- Venkat said yes to the proposed list on Dec 16 at 12:17Z ("Sure let's do that").
- One change from the list: the next and previous page of rows on Import are Ctrl+PgDown and Ctrl+PgUp, not plain Page Down and Page Up, so the grid keeps its own scroll keys.

## Open questions

- None.

## Done when

- [x] Each key above does its action, and only while its screen shows and its button can be used.
- [x] Each button's tooltip names its key, also after the page changes the tooltip.
- [x] A data file dropped on the window is imported; any other file is not taken.
- [x] No key sends rows or approves a plan.

## Files that change

- src/dataloaderpp/ui/components.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/data_page.py
- src/dataloaderpp/ui/prepare_page.py
- src/dataloaderpp/ui/mapping_page.py
- src/dataloaderpp/ui/validation_page.py
- src/dataloaderpp/ui/query_page.py
- src/dataloaderpp/ui/advisor_page.py
- src/dataloaderpp/ui/jobs_page.py
- tests/gui/test_shortcuts.py
- docs/FEATURES.md
- CHANGELOG.md
- BUILD_PLAN.md
- docs/TEST_PLAN.md
- docs/delivery/intent-ledger.md
- docs/intents/INT-083-shortcuts-on-every-screen/intent.md
- docs/intents/INT-083-shortcuts-on-every-screen/evidence/red-run.md
