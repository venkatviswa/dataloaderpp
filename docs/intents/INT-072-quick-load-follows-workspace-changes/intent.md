# INT-072: Quick Load follows workspace changes made while it is busy

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** GUI-04, ENV-08, QL-03
- **ADRs touched:** none
- **Size:** about two hours part-time
- **Status:** done (CI run owed)
- **Mockup:** none
- **Screen:** the Quick Load page while an import, check or run is on its worker (it looks the same; only what happens after a busy step changed)

## Why

The Dec 15 outside review of 19b96a9 (`docs/delivery/review-2026-12-15-execution.md`, finding 4, P1) found that `QuickLoadPage.show_workspace` and `set_environment` return when the page is busy, and nothing applies the change afterwards. A person who opens another workspace or picks another environment in the tree while a step runs is left with Quick Load showing the old workspace, with no word about it. Venkat asked for the review's findings to be built as intents once the existing set was done (Dec 15, 19:48Z), in this order (20:08Z, "Yes, that order").

## Scope

- `ui/quick_load_page.py`: while a step runs, the newest workspace change and the newest environment change wait. The running step keeps the workspace and environment it started with. When the step ends (done or failed), the page says how it ended, shows it, then applies what waited: the environment first, then the workspace.
  - An import or check whose workspace moved is set aside, with a plain message, and Quick Load starts over in the workspace picked.
  - A check is set aside too when the tree moved off the load's environment, so the plan isn't drafted and approval needs a fresh check.
  - A run's outcome is always said; when the workspace moved, the message adds that the job stays on the Jobs page of the workspace it ran in.
  - A workspace changed back to the open one before the step ends keeps the result. The waiting message is said once, however often the window repeats the change.
- `ui/quick_load_view.py`: `client_id` and `load_environment_id` for the page to compare with, `drop_check()` to set a check aside, and the four messages.

## Out of scope

- Other pages' busy handling.
- Cancelling a running import or check.

## Constraints

- No new library. Synthetic data only. No Salesforce call in tests.
- Tests that must not change: `tests/security/`.

## Decisions made before starting

- Venkat: "Some good feedback to break into intents. Once the existing set is done" (Dec 15, 19:48Z); "Yes, that order" (20:08Z).

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/quick_load_page.py
- src/dataloaderpp/ui/quick_load_view.py
- tests/gui/test_quick_load_busy.py
- tests/unit/test_ui_quick_load_view.py

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/gui/test_quick_load_busy.py | a workspace change during an import or check waits, then sets the result aside and starts over in the new workspace; changed back, the import is kept; an environment change during an import applies after it and keeps it; one during the check sets the check aside and a fresh check drafts the plan; the same environment keeps the check; a run keeps its workspace and its outcome is said before the move; a failed step still applies the change | the change is dropped; Quick Load stays on the old workspace |
| tests/unit/test_ui_quick_load_view.py | the presenter's open workspace and the load's environment; a check set aside leaves no plan or approval until a fresh check | no `client_id`, `load_environment_id` or `drop_check` |

## Done when

- [x] A workspace or environment change during a step is applied when the step ends
- [x] A stale import or check result is set aside, and approval needs a fresh check
- [x] A run's outcome is said before Quick Load moves
- [x] Full gate green (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
