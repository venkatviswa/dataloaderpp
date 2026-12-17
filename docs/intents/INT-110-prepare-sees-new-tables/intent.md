# INT-110: Prepare sees a table imported after it was first shown

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** PREP-01, GUI-01, GUI-05
- **ADRs touched:** none
- **Size:** an hour
- **Status:** in progress
- **Mockup:** none (a bug fix)

## Why

Venkat's hand test, Dec 17: after importing 100 rows into the new workspace ws3 and pressing Open in Prepare on the profile, Prepare said "This workspace has no tables yet. Import a file first." and its table picker was empty. Prepare had read ws3's tables while ws3 was still empty and kept that list, because showing the same workspace again changed nothing.

## Scope

- `ui/prepare_view.py`: `PreparePresenter.reload_tables()` reads the open workspace's tables again and keeps the table that is open (the first table is chosen when none was). `open_table` reads the tables again when it is asked for one it does not know.
- `ui/prepare_page.py`: `show_workspace` for the workspace already shown reads its tables again and repaints only when the list changed; the recipe in progress stays.
- `ui/shell.py`: going to Prepare (rail, strip, footer or Open in Prepare) reads the tables again.

## Out of scope

- Other pages' table lists (Data reloads after an import already; Map picks the newest table since INT-094).

## Constraints

- No new library. Tests that must not change: `tests/security/`.

## Decisions made before starting

- None.

## Open questions

- None.

## Departures

- Nothing yet.

## Files that change

- src/dataloaderpp/ui/prepare_view.py
- src/dataloaderpp/ui/prepare_page.py
- src/dataloaderpp/ui/shell.py
- BUILD_PLAN.md
- BUILD_STATUS.md
- CHANGELOG.md
- tests/gui/*.py
- docs/**

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/gui/test_prepare_sees_new_tables.py | Prepare shown while ws3 is empty, then a file imported and Open in Prepare pressed: Prepare lists the table, opens it and hides "no tables yet" | Picker empty |
| tests/gui/test_prepare_sees_new_tables.py | The same, going to Prepare on the strip | Picker empty |
| tests/gui/test_prepare_sees_new_tables.py | A second import keeps the table Prepare has open | Picker empty |

## Done when

- [ ] The tests above pass
- [ ] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] Screenshots in `evidence/screenshots/`
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
