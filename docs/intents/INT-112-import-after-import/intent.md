# INT-112: Import stays reachable after an import, with Replace this file; the rail follows the step

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** GUI-01, GUI-05, IMP-01
- **ADRs touched:** none
- **Size:** two hours
- **Status:** in progress
- **Mockup:** none (a hand-test fix in the Dec 17 look)

## Why

Venkat's hand test, Dec 17: "So I imported a file it took me to profile. But in the left side it is showin as 1. Also once I am in profile I am not able to go back to import. Is that intended ? What if I want to swap out the file." After an import the rail kept Import (step 1) lit while the page showed Profile, and Import on the strip or rail only ever showed the table's profile (INT-101), so there was no way back to Import to swap the file.

## Scope

- `ui/shell.py`: the rail lights the step the page shows. With a workspace open, Import or Profile lights Profile when the Data page shows the table and Import when it shows the Import view. An import from the shell goes on to Profile.
- `ui/data_page.py`: with a table open, Import shows the Import view: a "Current file" card with the table's name, a "Replace this file…" action (primary there), a note on what replacing does to the later steps, and "Add another table…". The title button reads "Add another table" once a table is in, with its own tooltip, so the two actions stay apart.
- Replace imports the new file as the workspace's newest table; Profile, Prepare and Map switch to it and the message says to check the recipe and mapping against its columns. Artifacts are written once and never deleted, so the old table is kept in the workspace, and the note says so.
- `ui/data_view.py`: `DataPresenter.table_id` names the open table.

## Out of scope

- Deleting the old table, and multi-file import (backlog).

## Constraints

- No new library. Tests that must not change: `tests/security/`.

## Decisions made before starting

- Replace keeps the recipe and mapping; they may still fit the new file's columns, and the steps' own checks say where they don't.

## Open questions

- None.

## Departures

- INT-101 showed the table's profile under the Import key; INT-112 shows the Import view there instead, as Venkat asked. These tests were changed to say so: `tests/gui/test_import_into_workspace.py` (the page after an import is Profile), `tests/gui/test_profile_before_run.py` (the title button reads "Add another table"), `tests/gui/test_shortcuts.py` (Ctrl+F is checked on Profile, where the grid is), `tests/gui/test_strip_follows_page.py`, `tests/gui/test_step_strip.py`, `tests/gui/test_steps_lead_on.py` (Import leads on to Profile) and `tests/gui/test_step_look.py`.

## Files that change

- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/data_page.py
- src/dataloaderpp/ui/data_view.py
- BUILD_PLAN.md
- BUILD_STATUS.md
- CHANGELOG.md
- tests/gui/*.py
- docs/**

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/gui/test_import_after_import.py | After an import the rail lights Profile, not Import | Import stays lit |
| tests/gui/test_import_after_import.py | Import on the strip shows the current file with Replace this file | no current-file card |
| tests/gui/test_import_after_import.py | The rail's Import button reaches the same view | as above |
| tests/gui/test_import_after_import.py | Replace brings the new file in, goes to Profile and moves Prepare to it | no Replace action |
| tests/gui/test_import_after_import.py | Add another table keeps its own words, apart from Replace | the button reads "Import another file" |

## Done when

- [ ] The tests above pass
- [ ] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] Screenshots in `evidence/screenshots/`
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
