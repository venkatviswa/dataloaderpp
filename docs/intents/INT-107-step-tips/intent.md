# INT-107: Step tips that say what each step is for and whether it is required

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** GUI-01, GUI-05
- **ADRs touched:** none
- **Size:** a few hours
- **Status:** done
- **Mockup:** none; the wording is shown to Venkat with a screenshot of the tip

## Why

Venkat, Dec 17, after the README refresh: "Can we add hover or one or two lines of text over the horizontal bar to briefly explain intent of each step and if it's mandatory or optional. Like what is import, what is profile , map etc."

## Scope

- `ui/home_view.py`: each step's one tooltip (INT-087) becomes three short lines: its place and name with Required or Optional, what the step is for, and what happens next or how to skip it.
- Required or Optional follows what the app enforces today (`ui/step_flow.py`): Import, Map, Validate and Load are required for a load through the steps; Profile and Prepare are optional, because Map needs only an imported table and Prepare with no steps hands the imported table on as is (INT-094).
- The strip, the rail and each page's step mark keep showing the same tip, as INT-087 set.

## Out of scope

- What each step enforces (INT-086, INT-094, INT-097). Profile's Continue still waits for a profile run; skipping Profile means picking Prepare or Map on the strip.
- Quick Load, which has its own steps.
- A new look for the strip (INT-087).

## Constraints

- No new library. Tests that must not change: `tests/security/`.
- Plain text, so screen readers read the same words.

## Decisions made before starting

- A hover tip on the strip, the rail and the page mark, not new lines drawn under the strip, so the approved strip (INT-087) keeps its height.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/home_view.py
- BUILD_PLAN.md
- BUILD_STATUS.md
- CHANGELOG.md
- tests/unit/*.py
- tests/gui/*.py
- docs/**

## Departures

- `tests/gui/test_step_look.py`: the tip now starts "Step 1 of 6: Import · Required" on its own line, so the test that it starts "Step 1 of 6: Import. " now checks the first line.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/gui/test_step_tips.py | Each step's tip says Required or Optional on its first line, as the app enforces | No such word |
| tests/gui/test_step_tips.py | Profile and Prepare say Optional; Import, Map, Validate and Load say Required | No such word |
| tests/gui/test_step_tips.py | Each tip is at most three lines, each under 70 characters | One line |
| tests/gui/test_step_tips.py | Hovering a pill on the strip shows that step's tip | Old one-line tip |

## Done when

- [x] The tests above pass
- [x] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [x] Red run saved in `evidence/` and quoted in the report
- [x] Screenshot of the tip in `evidence/screenshots/`
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit

## What changed from the plan

- Nothing: the tip wording is as shown to Venkat on Dec 17 with a screenshot of all six tips.
