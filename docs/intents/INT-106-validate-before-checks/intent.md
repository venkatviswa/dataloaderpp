# INT-106: Validate before any check has run

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** VAL-01, GUI-01, GUI-05
- **ADRs touched:** none
- **Size:** half a day
- **Status:** done
- **Mockup:** board 23 "Validate: nothing checked yet, cleaned up" on the mockup canvas, page "Screen cleanup (Dec 17)"; Venkat, Dec 17: "Good with mockups"

## Why

Venkat's hand test, Dec 17, on Validate before a run: a warning banner, dashes in the four tiles, an empty Issues list, a large empty details box and five greyed-out buttons, with no word on what to do first.

## Scope

- `ui/validation_page.py`: the setup row gets labels: Table and Saved mapping. With no mapping saved for the table, the mapping box is off and says so.
- `ui/validation_page.py`: before a run, the four tiles read "Not checked yet" in place of dashes.
- `ui/validation_page.py`: before a run, one panel replaces the Issues list and the details box: "Nothing checked yet", then a checklist in order: Import a table (ticked, with its name), Save a mapping for it on Map (with Go to Map while none is saved, ticked once one is), Run checks (on once a mapping is saved), and the line that these are local checks, not a Salesforce dry run. The banner it repeats goes.
- `ui/validation_page.py`: Fix in Prepare, Exclude affected rows, Export issue rows and Export clean rows show once a run has found something to act on.

## Out of scope

- What the checks do (INT-092, INT-097, INT-099).
- The page after a clean run (INT-097).

## Constraints

- No new library. Tests that must not change: `tests/security/`.
- The out-of-date mapping notice of INT-097 still shows when it applies.

## Decisions made before starting

- The layout is the one on board 23, which Venkat approved.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/validation_page.py
- src/dataloaderpp/ui/validation_view.py
- src/dataloaderpp/ui/components.py
- src/dataloaderpp/ui/theme.py
- src/dataloaderpp/ui/skins.py
- src/dataloaderpp/ui/shell.py
- tests/unit/*.py
- tests/gui/*.py
- docs/**

## Departures

- `tests/gui/test_validation_redesign.py`: the tiles test expected a blank share before a run; it now expects "Not checked yet".

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/gui/test_validate_before_checks.py | The Table and Saved mapping boxes have visible labels | No labels |
| tests/gui/test_validate_before_checks.py | Before a run, the tiles read "Not checked yet" | Dashes |
| tests/gui/test_validate_before_checks.py | Before a run, the checklist shows Import ticked, Go to Map while no mapping is saved, and Run checks off until one is | Empty Issues list and details box |
| tests/gui/test_validate_before_checks.py | Fix, Exclude and both Export buttons are hidden before a run and show after a run that finds issues | Shown greyed out |
| tests/gui/test_validate_before_checks.py | Go to Map opens the Map step | No such button |

## Done when

- [x] The page matches board 23, and the tests above pass
- [x] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [x] Red run saved in `evidence/` and quoted in the report
- [x] Screenshots of the page in the four skins in `evidence/screenshots/`
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit

## What changed from the plan

- Saved mappings are kept for the workspace, not for one table, so the mapping box is off while the workspace has no saved mapping at all.
- The checklist's Run checks step has no button of its own: Run checks in the title row stays the page's one primary action, and the step says what still stands in its way (for example, a target environment).
- Before a run the footer (the local-checks line and Export clean rows) is hidden too; its line sits in the checklist.
- The bar above the steps that says Validate needs a saved mapping, with its own Go to Map, is the window's step check (INT-086) and stays as it is on every step.
