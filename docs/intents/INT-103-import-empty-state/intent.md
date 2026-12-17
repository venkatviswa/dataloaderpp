# INT-103: Import screen before a table is in

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** EXP-01, GUI-01, GUI-05
- **ADRs touched:** none
- **Size:** half a day
- **Status:** planned
- **Mockup:** board 20 "Import: empty workspace, cleaned up" on the mockup canvas, page "Screen cleanup (Dec 17)"; Venkat, Dec 17: "Good with mockups"

## Why

Venkat's hand test, Dec 17 (02:01Z), on the Import step of an empty workspace: "Looks blank", then "Can you clean this screen make it look more aesthetic too." INT-093 added the Import file button, but the page still draws the search box, Filter, Sort, Columns, More and the grid's footer with no table behind them, greyed out, and the step icon sits above the title instead of beside it.

## Scope

- `ui/data_page.py`: while the open workspace has no table, the page shows one drop area in place of the toolbar, grid and Column profile: the file icon, "Drop a file here to import it", a Choose a file button, the shortcut (Cmd+I on macOS, Ctrl+I elsewhere), the file types it takes (CSV, TSV and TXT, Excel .xlsx, Parquet) and one line on delimiter and encoding. Under it, an "After the import" strip names the next three steps and says the original file isn't changed. The toolbar, grid, pager and Column profile appear once a table is in. Open in Prepare is hidden until then.
- `ui/data_page.py`: the step mark sits beside the title, centred on it.
- `ui/data_page.py`: a file dropped on the drop area imports into the open workspace, as a drop on the window does (INT-093).

## Out of scope

- Importing several files at once (BACKLOG, Dec 16).
- Home's Quick import card.

## Constraints

- No new library. Tests that must not change: `tests/security/`.
- Every word on the drop area is true of the app today: only the file types the importer takes, and the encoding picker of INT-085.

## Decisions made before starting

- The layout is the one on board 20, which Venkat approved.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/data_page.py
- src/dataloaderpp/ui/data_view.py
- src/dataloaderpp/ui/components.py
- src/dataloaderpp/ui/theme.py
- src/dataloaderpp/ui/skins.py
- src/dataloaderpp/ui/shell.py
- tests/unit/*.py
- tests/gui/*.py
- docs/**

## Departures

- None yet.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/gui/test_import_empty_state.py | With no table, the drop area shows its heading, Choose a file, the shortcut and the four file types | No drop area |
| tests/gui/test_import_empty_state.py | With no table, the toolbar, grid, pager, Column profile and Open in Prepare are hidden | Shown greyed out |
| tests/gui/test_import_empty_state.py | Choose a file and a file dropped on the drop area add a table to the open workspace, and the table tools then show | No drop area |
| tests/gui/test_import_empty_state.py | The step mark's centre lines up with the title's | Mark above the title |

## Done when

- [ ] The page matches board 20, and the tests above pass
- [ ] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] Screenshots of the page in the four skins in `evidence/screenshots/`
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit

## What changed from the plan

- Nothing yet.
