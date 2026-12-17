# INT-105: Map setup with labels and an empty start

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** MAP-01, GUI-01, GUI-05
- **ADRs touched:** none
- **Size:** half a day
- **Status:** done
- **Mockup:** board 22 "Map: labelled setup and an empty start, cleaned up" on the mockup canvas, page "Screen cleanup (Dec 17)"; Venkat, Dec 17: "Good with mockups"

## Why

Venkat's hand test, Dec 17, on Map: the setup row was four boxes with no labels, the last after a bare "on", and with no object picked the page showed empty field lists and an empty Details panel, so nothing said where to start.

## Scope

- `ui/mapping_page.py`: the setup row gets a label over each box: Table, Salesforce object, Operation, Match rows on. Until an object is picked, the object box is the one marked to start, and Match rows on is off and says it lists External ID fields once an object is picked.
- `ui/mapping_page.py`: with no object picked, the main area shows "Pick a Salesforce object to start", a line on what Auto-suggest does next, and Pick an object (which opens the object box), with Auto-suggest off. Your columns list stays, with a count of mapped columns.
- `ui/mapping_page.py`: the Details and Checks panel shows only once a row is picked.

## Out of scope

- How Auto-suggest matches, and the Connect canvas (INT-100).
- Saved mappings and .sdl or Excel import.

## Constraints

- No new library. Tests that must not change: `tests/security/`.
- Every keyboard path that works today still works: the boxes keep their tab order and shortcuts.

## Decisions made before starting

- The layout is the one on board 22, which Venkat approved.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/mapping_page.py
- src/dataloaderpp/ui/mapping_view.py
- src/dataloaderpp/ui/components.py
- src/dataloaderpp/ui/theme.py
- src/dataloaderpp/ui/skins.py
- tests/unit/*.py
- tests/gui/*.py
- docs/**

## Departures

- `tests/gui/test_mapping_redesign.py`: the one-line setup test no longer looks for the "on" label, which this intent removes.
- `tests/gui/test_shortcuts.py`: the Enter-on-a-mapping-row test picks an object first, since the Connect canvas now shows only once an object is picked.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/gui/test_map_setup.py | Each setup box has a visible label (Table, Salesforce object, Operation, Match rows on) tied to it for screen readers | No labels |
| tests/gui/test_map_setup.py | With no object, the main area says "Pick a Salesforce object to start", Pick an object opens the object box, and Auto-suggest is off | Empty field lists |
| tests/gui/test_map_setup.py | With no object, Match rows on is off and says what it will list | Empty box |
| tests/gui/test_map_setup.py | Details shows only once a row is picked | Empty Details panel |

## Done when

- [x] The page matches board 22, and the tests above pass
- [x] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [x] Red run saved in `evidence/` and quoted in the report
- [x] Screenshots of the page in the four skins in `evidence/screenshots/`
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit

## What changed from the plan

- Details and Checks wait for an object, not for a picked row: Checks lists missing required fields before any row is picked, so hiding it until a row is picked would hide those.
- The start panel counts your columns, not mapped columns: with no object, none can be mapped yet.
- While the start panel shows, the mapped, to review and excluded counts are hidden (they read "9 excluded" before any choice), and Pick an object is the one primary action; Save mapping takes it back once an object is picked.
