# INT-114: Map's line with no org says what the Connect card says

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** GUI-01, GUI-05, MAP-01
- **ADRs touched:** none
- **Size:** half an hour
- **Status:** done
- **Mockup:** none (a hand-test fix in the Dec 17 look)

## Why

Venkat's hand test, Dec 17 (screenshot of Map with no org): the line under Map's title said "Pick a target environment in the left panel to read its fields", while the Connect card below it (INT-108) says to connect an org in the Environment Manager. There is no left panel by that name, and "target environment" is not the word the card uses.

## Scope

- `ui/mapping_view.py`: `NO_ENVIRONMENT` now reads "Connect an org to read its fields. Pick one in the Environment Manager and connect it."

## Out of scope

- Validate and Query have the same "left panel" wording; they were not part of this finding.

## Constraints

- No new library. Tests that must not change: `tests/security/`.

## Decisions made before starting

- None.

## Open questions

- None.

## Departures

- `tests/unit/test_mapping_view.py` matched the old words; it now matches "Connect an org to read its fields".

## Files that change

- src/dataloaderpp/ui/mapping_view.py
- BUILD_PLAN.md
- BUILD_STATUS.md
- CHANGELOG.md
- tests/unit/*.py
- tests/gui/test_map_subtitle_card.py
- docs/**

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_map_subtitle.py | The line names no left panel | it says "left panel" |
| tests/unit/test_map_subtitle.py | The line uses the Connect card's words | as above |

## Done when

- [x] The tests above pass
- [x] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [x] Red run saved in `evidence/` and quoted in the report
- [x] Screenshots in `evidence/screenshots/`
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
