# INT-113: One visible line under the step strip says what the step is for

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** GUI-01, GUI-05
- **ADRs touched:** none
- **Size:** an hour
- **Status:** in progress
- **Mockup:** none (a hand-test fix in the Dec 17 look)

## Why

Venkat's hand test, Dec 17: "Also I am not seeing the help or purpose of each step below the bar. Was that missed ?" The step tips (INT-107, INT-108) showed only on hover over the strip, so the purpose of a step was never visible on its own.

## Scope

- `ui/home_view.py`: `step_line(step)` gives one line from the same words as the tips: the step, whether it is required or optional, whether it needs a connected org, what it does and what comes next.
- `ui/shell.py`: the line sits under the strip in the strip bar and changes with the step on screen. Pages without the strip (Home, Settings, the tools) show none.

## Out of scope

- The tips on hover stay as they are.

## Constraints

- No new library. Tests that must not change: `tests/security/`.

## Decisions made before starting

- The line uses the tips' words, so the two never disagree.

## Open questions

- None.

## Departures

- None.

## Files that change

- src/dataloaderpp/ui/home_view.py
- src/dataloaderpp/ui/shell.py
- BUILD_PLAN.md
- BUILD_STATUS.md
- CHANGELOG.md
- tests/unit/*.py
- tests/gui/*.py
- docs/**

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_step_line.py | Each step has one line that starts with its name | no `step_line` |
| tests/unit/test_step_line.py | Import, Profile, Map and Load lines say required or optional and any org need | as above |
| tests/gui/test_step_line.py | The line under the strip follows the step on screen | as above |
| tests/gui/test_step_line.py | Home shows no step line | as above |

## Done when

- [ ] The tests above pass
- [ ] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] Screenshots in `evidence/screenshots/`
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
