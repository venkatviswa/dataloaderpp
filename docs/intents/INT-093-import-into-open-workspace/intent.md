# INT-093: Import into the open workspace

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** EXP-01, GUI-01, GUI-05
- **ADRs touched:** none
- **Size:** half a day
- **Status:** done
- **Mockup:** none; a bug fix to the Import page drawn in "Step flow (Dec 16)". The page's look is reviewed on its own, with a mockup, before any redesign

## Why

Venkat's hand test, Dec 17 (02:01Z), on the Import step of an empty workspace: "Looks blank. No option to browse and import anything. Seems like bug?" The Import page (the Data page renamed by INT-080) has no import button, and the only control under the title is the table chooser, empty because there are no tables. Cmd+I worked (02:02Z), but it made a new workspace named after the file instead of adding a table to the open workspace, ws2.

## Scope

- `ui/presenter.py`: import a file into the open workspace the way quick import reads it (delimiter guess, encoding, CSV, Excel or Parquet). Quick import shares the same reading.
- `ui/shell.py`: Cmd+I (Ctrl+I), a file dropped on the window and the Import page's button import into the open workspace when one is open; with none open, they make a new workspace as before (INT-057, INT-083). The status bar names the workspace the rows went into. An encoding the CSV needs is still asked for (INT-085).
- `ui/data_page.py`: an Import file button beside the title, primary while the workspace has no tables; the table chooser hidden while there are none.
- `ui/help_view.py`: the shortcut sheet says Ctrl+I imports into the open workspace, or a new one.

## Out of scope

- The Import screen's look (Venkat, 02:01Z: "clean this screen make it look more aesthetic"): reviewed and drawn on the mockup canvas for his OK first. That includes the Column profile labels with no values before profiling.
- Importing several files at once (BACKLOG, Dec 16).

## Constraints

- No new library. Tests that must not change: `tests/security/`.
- A refused file adds nothing to the open workspace.

## Decisions made before starting

- Home's Quick import card keeps making a new workspace: Home has no open workspace to add to.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/presenter.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/data_page.py
- src/dataloaderpp/ui/help_view.py
- tests/unit/*.py
- tests/gui/*.py
- docs/**

## Departures

- `src/dataloaderpp/ui/home_view.py`: the new `NoOpenWorkspaceError` sits beside the quick import errors it shares a family with. No existing test changed.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/gui/test_import_into_workspace.py | The Import page has an Import file button | Button missing |
| tests/gui/test_import_into_workspace.py | The table chooser is hidden while the workspace has no tables | Chooser visible |
| tests/gui/test_import_into_workspace.py | The button adds the file as a table of the open workspace | Button missing |
| tests/gui/test_import_into_workspace.py | Ctrl+I with a workspace open adds a table to it, no new workspace | New workspace made |
| tests/gui/test_import_into_workspace.py | A dropped file with a workspace open adds a table to it | New workspace made |
| tests/gui/test_import_into_workspace.py | A CSV that isn't UTF-8 asks for its encoding and imports into the open workspace | New workspace made |
| tests/gui/test_import_into_workspace.py | With no workspace open, Ctrl+I still makes a new workspace | (passes; guards INT-057) |
| tests/unit/test_import_into_workspace.py | The presenter refuses with no workspace open | No method |

## Done when

- [x] The Import page imports into the open workspace; Cmd+I and a drop do too
- [x] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit

## What changed from the plan

- Nothing in scope. The page's look, the Column profile panel's empty labels and the step bar after an import are left for the Import screen proposal.
