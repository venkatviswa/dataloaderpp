# INT-097: Validate after a clean run and after a new mapping

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** VAL-01, VAL-09, AC-06, GUI-01, GUI-05
- **ADRs touched:** none
- **Size:** half a day
- **Status:** done
- **Mockup:** none; a bug fix to Validate (INT-031) and the step flow (INT-086)

## Why

Venkat's hand test, Dec 17. After a run with no issues, Validate still read "No issues yet. Run the checks first." with a large empty "Pick an issue" panel. Then he saved mapping v3 on Map (BillingState column to BillingStateCode) and pressed Continue to Validate, and Load planned with v2 twice: Validate's last run, made with v2, still stood, the step strip showed Validate done, and Continue to Load handed that run's version on. Two runs sent BillingState again.

## Scope

- `ui/validation_view.py`: a run with no issues says "No issues found in N rows."; the presenter knows the newest saved mapping version and calls a run made with an older one out of date ("Mapping v3 was saved after these checks. Run the checks again."); `hand_off` refuses an out-of-date run.
- `ui/validation_page.py`: the empty issue panel folds away after a clean run; the banner shows the out-of-date line.
- `ui/step_flow.py` and `ui/shell.py`: an out-of-date run keeps Continue to Load off with that reason, and the step strip shows Validate as not done.
- `ui/plan_load_panel.py`: Check and plan refuses rows checked against an older mapping version than the newest saved one.

## Out of scope

- Anything beyond the bug as found in the hand test; layout changes wait for the Import and Map cleanup on the mockup canvas.

## Constraints

- No new library. Tests that must not change: `tests/security/`.
- Synthetic data only; no live Salesforce calls in tests.

## Decisions made before starting

- None.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/validation_view.py
- src/dataloaderpp/ui/validation_page.py
- src/dataloaderpp/ui/step_flow.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/plan_load_panel.py
- src/dataloaderpp/ui/quick_load_view.py
- tests/unit/*.py
- tests/gui/*.py
- docs/**

## Departures

- The GUI test is `tests/gui/test_validate_clean_and_stale.py` (covers the clean run and the out-of-date run together), not `test_validate_after_new_mapping.py`.
- A clean run reads "No issues found" as the title with "All N rows passed the checks. M rows are set aside." under it, rather than one line.
- `src/dataloaderpp/application/quick_load/service.py`: gains `newest_version()`, so an open plan can tell a newer saved version; `plan_load_panel.py` needed no change, since it shows `check_job`'s refusal as it is.
- `tests/gui/test_plan_this_load.py`: its stand-in for Validate's presenter gains `stale`, which the shell now reads.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_validation_view.py | A clean run says "No issues found in 100 rows." | Says "No issues yet" |
| tests/unit/test_validation_view.py | A newer saved mapping makes the run out of date and hand_off refuses it | Hands off the old version |
| tests/unit/test_step_flow.py | An out-of-date run keeps Continue to Load off | On |
| tests/gui/test_validate_after_new_mapping.py | Save v3 on Map, open Validate: the banner asks to rerun and the strip shows Validate not done | Done, Continue on |

## Done when

- [x] The bug as found no longer happens, and the tests above pass
- [ ] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit

## What changed from the plan

- The refusal for a plan already open on Load sits in `QuickLoadPresenter.check_job`, before anything signs in, and names Validate as the place to rerun.
