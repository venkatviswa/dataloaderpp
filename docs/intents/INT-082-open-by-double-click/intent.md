# INT-082: Open a workspace by double-click or Enter

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** GUI-01, GUI-02
- **ADRs touched:** none
- **Size:** about an hour
- **Status:** done (CI run owed)
- **Mockup:** none needed; the screen looks the same
- **Screen:** Home's recent workspaces and unassigned lists

## Why

Venkat, Dec 16 (12:01Z): "Can we double click on a workspace to open it. It's easier option than going all the way to right and clicking open. Clicking open can still be there but a back up."

The recent list already opened on double-click (INT-012), but nothing said so and the window gave no sign it had opened. The unassigned list didn't open on double-click, and neither list opened on Enter.

## Scope

- `ui/shell.py`: both lists on Home open the workspace when you double-click a row or press Enter on it (Qt's "activated", so a double-click opens once). Both lists carry the tooltip "Double-click a workspace or press Enter to open it." Opening shows "Opened <name>" in the status bar. The Open buttons stay as they were.

## Out of scope

- Keyboard and mouse shortcuts on the other screens. Venkat asked for a recommendation first ("let's figure out easy keyboard / mouse short cuts in each screen and recommend"); the proposal goes to him before any of it is built.
- Jumping to the step the workspace stopped at when it opens.

## Constraints

- No new library. No new icon file. Synthetic data only. No Salesforce call.
- Tests that must not change: `tests/security/`.

## Decisions made before starting

- Venkat's request above (Dec 16, 12:01Z).

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/shell.py
- tests/gui/test_open_by_double_click.py
- CHANGELOG.md
- BUILD_PLAN.md
- docs/TEST_PLAN.md
- docs/delivery/intent-ledger.md
- docs/intents/INT-082-open-by-double-click/intent.md
- docs/intents/INT-082-open-by-double-click/evidence/red-run.md
