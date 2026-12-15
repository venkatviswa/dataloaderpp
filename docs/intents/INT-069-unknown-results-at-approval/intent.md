# INT-069: Unknown validation results and the full warning count at approval

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** VAL-06, QL-03, QL-08, AC-32
- **ADRs touched:** none
- **Size:** about half a day part-time
- **Status:** done (CI run owed)
- **Mockup:** none
- **Screen:** one new card on the Check step of the Quick Load page (mockup 10) and one new safeguard chip at approval; pictures in `evidence/screenshots/`

## Why

The Dec 15 outside review (finding 2, confirmed in code) found that results the check could not settle reached approval unnoticed. `QuickCheck.blocking_reasons` covers a blocked mapping, blocked rows, a blocked budget and an Advisor block, but not a mapping whose readiness is Unknown or rows whose result is unknown (`rows_unknown`). The approval's warning count was the Load Advisor's alone, so validation warnings and unknown rows were not counted.

## Policy (Venkat's call, Dec 15)

"Allow after confirm": unknown results never block the load, and the plan is made only after the person sees them and confirms on screen. On the command line the confirm is `--accept-unknown` on `dlpp plan create`; approving stays a separate typed step at a terminal.

## Scope

- `core/quick_load.py`: `QuickCheck.unknowns` (mapping readiness Unknown, rows with an unknown result) and `QuickCheck.warnings` (the mapping's warning, rows with warnings, then the Advisor's warnings). New `QuickLoadUnknownNotAcceptedError` (`quick_load_unknown_not_accepted`, exit 10).
- `application/quick_load/service.py`: `draft_plan(..., accept_unknown=False)` refuses a check with unknown results unless accepted; a blocked check is refused first, so accepting never lets a block through. The `quick_load.planned` log event counts the accepted unknown results.
- `ui/quick_load_view.py`: a check with unknown results stays at step 4 (`awaiting_unknown`, `unknowns()`); `accept_unknown()` drafts the plan and moves to step 5. The approval lists the unknown results first under Warnings to review, counts every warning in its chip, and adds an "N unknown result(s) accepted" safeguard.
- `ui/quick_load_page.py`: a "Results the check could not settle" card on the Check step with the unknown lines and a tick box; the bottom button reads "Continue with unknown results" and stays off until the box is ticked.
- `cli/commands/plans.py`: `dlpp plan create` refuses unknown results with exit 10 (`unknown_not_accepted`) and lists them, unless `--accept-unknown`; the result names the accepted unknown results and every warning.
- `scripts/ui_screenshots.py`: two Quick Load scenes for the unknown check, before and after the confirm.

## Out of scope

- Changing how validation decides a row is unknown (lookups it could not check stay unknown).
- Recording the acceptance in the frozen plan's hash; the log event and the approval screen carry it.

## Constraints

- No new library. Synthetic data only. No Salesforce call.
- Tests that must not change: the INT-044 Quick Load gates (`tests/security/test_quick_load_gates.py`). Assertions that may change, and why: none expected.

## Decisions made before starting

- Venkat chose "Allow after confirm" (Dec 15, 21:18Z).

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/quick_load.py
- src/dataloaderpp/application/quick_load/service.py
- src/dataloaderpp/ui/quick_load_view.py
- src/dataloaderpp/ui/quick_load_page.py
- src/dataloaderpp/cli/commands/plans.py
- src/dataloaderpp/cli/exit_codes.py
- scripts/ui_screenshots.py
- tests/unit/test_core_quick_load.py
- tests/unit/test_quick_load_service.py
- tests/unit/test_ui_quick_load_view.py
- tests/unit/test_cli_plan_create_and_run.py
- tests/gui/test_quick_load_page.py

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_core_quick_load.py | the new refusal has exit 10 and keeps what is unknown | no exit code for it |
| tests/unit/test_quick_load_service.py | unknown results don't block; a clean check has none; a plan needs acceptance; an accepted plan freezes; acceptance never passes a block; the warnings count the mapping and rows as well as the Advisor | `QuickCheck` has no `unknowns` or `warnings`; `draft_plan` takes no `accept_unknown` |
| tests/unit/test_ui_quick_load_view.py | unknown results wait at the check; accepting drafts the plan and shows the safeguard; a clean check never asks; the approval counts every warning | the plan is drafted at once; the count is the Advisor's |
| tests/unit/test_cli_plan_create_and_run.py | `plan create` refuses unknown results with exit 10 and names `--accept-unknown`; with it, plans but never approves; never plans a blocked check | no such option; the plan is made |
| tests/gui/test_quick_load_page.py | the card, the tick box and the button that stays off until ticked; no card on a clean check | no card |

## Done when

- [x] Unknown results never reach a plan without an on-screen confirm (or `--accept-unknown`)
- [x] The approval counts validation and mapping warnings and lists unknown results
- [x] Full gate green (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
