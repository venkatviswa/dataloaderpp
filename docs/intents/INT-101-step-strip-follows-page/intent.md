# INT-101: The step strip follows the page shown

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** GUI-01, GUI-05
- **ADRs touched:** none
- **Size:** two hours
- **Status:** done
- **Mockup:** none; a bug fix to the step strip (INT-087)

## Why

Venkat's hand test, Dec 17: "The current screen should be profile but it shows as though it's in import here at the top if you notice". Import and Profile share the Data page, and the strip's "here" and the page mark follow the rail button used to reach it, so after an import the profile showed under an Import "here".

## Scope

- `ui/shell.py`: on the Data page, "here" and the page mark follow what the page shows: the import screen (no table open) marks Import; an open table with its profile marks Profile. They update when an import opens a table and when the page goes back to the import screen.
- `ui/data_page.py`: tells the shell when it moves between the import screen and a table (a signal or a read-only property).

## Out of scope

- The Import page's look: that waits for the cleanup on the mockup canvas.

## Constraints

- No new library. Tests that must not change: `tests/security/`.
- Synthetic data only; no live Salesforce calls in tests.

## Decisions made before starting

- None.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/data_page.py
- tests/gui/*.py
- docs/**

## Departures

- `tests/gui/test_steps_lead_on.py` and `tests/gui/test_step_strip.py`: three cases from INT-080 and INT-086 change with the new rule. With a table open, the Data page under Import is now the Profile step and leads to Prepare (it led to Profile); Profile with no table shows the import screen as the Import step, which says "Import a table first." (it showed a gap note); the strip marks Profile on the Data page when a table is open.
- `tests/gui/test_step_look.py`: with a table open, the Data page's title mark is now the Profile icon and tip (it was Import's), for the same reason.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/gui/test_strip_follows_page.py | Open the Import step, import a file: the strip marks Profile "here" and the page mark reads Profile | Import |
| tests/gui/test_strip_follows_page.py | With no table open, the Data page marks Import | — (keeps working) |

## Done when

- [x] The bug as found no longer happens, and the tests above pass
- [x] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit

## What changed from the plan

- The step footer follows the same rule as the strip, since it reads the same step.
