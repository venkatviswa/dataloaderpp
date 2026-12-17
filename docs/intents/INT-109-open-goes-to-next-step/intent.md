# INT-109: Opening a workspace takes you to its next step

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** §3.2 (Home), GUI-01, GUI-02, GUI-05
- **ADRs touched:** none
- **Size:** a few hours
- **Status:** in progress
- **Mockup:** none; shown to Venkat with screenshots

## Why

Venkat's hand test, Dec 17: "I created workspace ws3. But double clicking doesn't open it. Also clicking open doesn't do anything. Is it supposed to take me to import screen ?" ws3 was already the open workspace, so Open, the row's double-click and Enter changed nothing on screen. Asked whether opening should take him to the workspace's next step, he said: "Yes it's misleading. Let's fix it in a way that's very friendly."

## Scope

- `ui/shell.py`: opening a workspace from Home (double-click or Enter on a recent or unassigned row, the details panel's button, the header's Open workspace…, and a new workspace once it is made) opens it and takes the window to its next step: Import for an empty one, then Profile, Prepare, Map, Validate or Load. A workspace that is already open is not opened again; the window just goes on to its next step. Resume on the Continue working card does the same.
- The status bar says what happened and what comes next: "Opened ws3. Next step: Import." or "ws3 is open. Next step: Import."
- The details panel's button reads "Continue: Import" (the next step's name) for the open workspace and "Open" for any other, with a tooltip saying where it goes.
- `ui/home_view.py`: the words above, kept beside the step names.
- The lists' hint says opening goes to the next step.

## Out of scope

- Quick offline import, which already goes to the imported table.
- What each step's page shows.

## Constraints

- No new library. Tests that must not change: `tests/security/`.

## Decisions made before starting

- The next step is the one the Continue working card and the step tracker already show (INT-057), so Home, the card and the button agree.

## Open questions

- None.

## Departures

- `tests/gui/test_open_by_double_click.py` (INT-082) expected the old status line "Opened First." and the old hint; both now name the next step.

## Files that change

- src/dataloaderpp/ui/home_view.py
- src/dataloaderpp/ui/presenter.py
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
| tests/unit/test_open_words.py | Button label, tooltip and status line for an open and a closed workspace, at each step and with all steps done | No such words |
| tests/gui/test_open_goes_to_next_step.py | Double-click on the open workspace's row goes to Import and says it is open | Stays on Home |
| tests/gui/test_open_goes_to_next_step.py | Enter on a closed workspace opens it and goes to its next step | Stays on Home |
| tests/gui/test_open_goes_to_next_step.py | The details button reads "Continue: Import" for the open one and goes there | Reads "Open", does nothing |
| tests/gui/test_open_goes_to_next_step.py | The details button reads "Open" for a closed one | (guard) |
| tests/gui/test_open_goes_to_next_step.py | A new workspace lands on Import | Stays on Home |
| tests/gui/test_open_goes_to_next_step.py | The lists' hint names the next step | Old hint |

## Done when

- [ ] The tests above pass
- [ ] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] Screenshots in `evidence/screenshots/`
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
