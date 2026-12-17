# INT-095: Keep all suggestions on Map

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** MAP-01, MAP-02, GUI-01, GUI-05
- **ADRs touched:** none
- **Size:** half a day
- **Status:** in progress
- **Mockup:** none; a bug fix to Map drawn in "Map (Dec 15)". The Connect canvas's lines are reviewed with the Import screen cleanup, on the mockup canvas, before any change

## Why

Venkat's hand test, Dec 17 (02:09Z), on Map after Auto-suggest with insert: "I chose insert. Did auto mapping. But continue to validate is disabled". The summary read "0 mapped · 14 to review · 1 excluded · All required fields covered" and the checks passed, but Save was off and Continue to Validate said "Save the mapping first. 14 columns still need review." The only way on was to pick each of the 14 columns and press Keep this suggestion (or Enter), and nothing on screen said so.

## Scope

- `ui/mapping_view.py`: count the suggestions waiting for review, and how many of them are High confidence (95% or more); keep them all, or only the High ones, as reviewed, with words for the status line.
- `ui/mapping_page.py`: beside Auto-suggest, "Keep all 14 suggestions" while suggestions wait, and "Keep 11 high only" when some of them are below High. Both hide when nothing waits.
- `ui/step_flow.py`: with suggestions waiting, Continue to Validate names the next move: "Review the 14 suggested columns first: press Keep all suggestions, or pick each and press Enter." With none waiting, today's "Save the mapping first."
- Save's reason uses the same verb: "Keep or change the 14 suggested fields first."

## Out of scope

- The Connect canvas's suggestion lines (Venkat's photo shows them crossing and bunching where the target list ends): drawn in the Import and Map cleanup proposal for his OK first.
- Saving on his behalf: Keep all marks the suggestions reviewed; Save stays his press.

## Constraints

- No new library. Tests that must not change: `tests/security/`.
- Suggestions are still never applied without a press (the review note under the columns stays true).

## Decisions made before starting

- One button for all, and a High-only button only when it would keep fewer than all, so the common case shows one control.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/mapping_view.py
- src/dataloaderpp/ui/mapping_page.py
- src/dataloaderpp/ui/step_flow.py
- tests/unit/*.py
- tests/gui/*.py
- docs/**

## Departures

- None yet.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_mapping_view.py | Keep all marks every suggestion reviewed and Save turns on | No such method |
| tests/unit/test_mapping_view.py | Keep high only leaves Medium and Low suggestions to review | No such method |
| tests/unit/test_step_flow.py | Map with suggestions waiting names Keep all suggestions | Old words |
| tests/gui/test_keep_all_suggestions.py | The buttons show only while suggestions wait, with counts | No buttons |
| tests/gui/test_keep_all_suggestions.py | Keep all then Save turns on Continue to Validate | No buttons |

## Done when

- [ ] Keep all and Keep high only work; Continue to Validate says what to do next
- [ ] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
