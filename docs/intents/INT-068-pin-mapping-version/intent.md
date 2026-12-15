# INT-068: Pin the mapping version through Quick Load and plan create

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** VAL-01, QL-03, §11.2, AC-06
- **ADRs touched:** none
- **Size:** about half a day part-time
- **Status:** done (CI run owed)
- **Mockup:** none

## Why

The Dec 15 outside review (finding 1, confirmed in code) found that Quick Load can check one mapping version and freeze another. `QuickLoadService.check` loads the newest saved version, the validation run loads the newest again on its own, and `request` hashes the mapping the page still holds. If another window or a terminal saves a newer version between the save and the check, or the page's mapping changes after the check, the rows checked are not the rows the plan sends.

## Scope

- `core/quick_load.py`: `QuickCheck` carries the saved mapping version it checked (`mapping_version`: ID, number, SHA-256). New `QuickLoadMappingChangedError` (`quick_load_mapping_changed`, exit 10, like a blocked check): the mapping is not the version the check used.
- `application/quick_load/service.py`: `check(..., version=...)` loads that version once (the newest only when none is given) and runs validation on the same number, so the mapping report, the validation run and the advice all see one version. `request` takes the mapping hash from the checked version and refuses a mapping whose hash differs. `draft_plan` refuses a request whose mapping hash is not the checked version's.
- `ui/quick_load_view.py`: the check runs on the version the page saved (`save_mapping` already keeps its number); with no saved version the check refuses.
- `cli/commands/plans.py`: `dlpp plan create` checks the version it just saved (or found unchanged), not the newest.

## Out of scope

- Unknown validation results and the warning count at approval: INT-069.
- Showing the version number on the page beyond what the Map and Check steps already show.

## Constraints

- No new library. Synthetic data only. No Salesforce call.
- Tests that must not change: the INT-044 Quick Load gates (`tests/security/test_quick_load_gates.py`). Assertions that may change, and why: none expected.

## Decisions made before starting

- A mismatch refuses with a reason and sends the person back to check again; nothing picks a version silently.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/quick_load.py
- src/dataloaderpp/application/quick_load/service.py
- src/dataloaderpp/ui/quick_load_view.py
- src/dataloaderpp/cli/commands/plans.py
- src/dataloaderpp/cli/exit_codes.py
- tests/unit/test_quick_load_service.py
- tests/unit/test_ui_quick_load_view.py
- tests/unit/test_cli_plan_create_and_run.py
- tests/unit/test_send_service.py

## Departures

- `tests/unit/test_send_service.py`: the helper that builds a plan for a mapping hash no saved version has now freezes it through the plan service, since Quick Load refuses such a plan. The send test's assertions did not change.
- `tests/unit/test_cli_plan_create_and_run.py` gained one guard test; it passed before the change.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_quick_load_service.py | a check pins the version it was given even when a newer one is saved; the validation run used that same version; `request` and `draft_plan` refuse a mapping that is not the checked version | `check` takes no `version`; `QuickCheck` has no `mapping_version` |
| tests/unit/test_ui_quick_load_view.py | the page's check uses the version it saved, not a newer one saved elsewhere | the newer version is checked |
| tests/unit/test_cli_plan_create_and_run.py | `plan create` freezes the hash of the version it saved | (passes today by chance; kept as a guard) |

## Done when

- [x] The check, the validation run and the frozen plan name one mapping version
- [x] A mapping that changed after the check is refused before a plan is frozen
- [x] Full gate green (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
