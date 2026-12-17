# INT-098: The Load page after a run

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** §11.3, QL-03, AC-11, GUI-04
- **ADRs touched:** none
- **Size:** half a day
- **Status:** done
- **Mockup:** none; a bug fix to Plan this load (INT-088) and Jobs (INT-042)

## Why

Venkat's hand test, Dec 17. Plan this load showed a "1 warning to review" chip that did nothing when pressed, and the warning's words were nowhere on the page (Quick Load lists them; the Load step's panel doesn't). After each run the panel said "100 failed" but Job history didn't list the new job (it showed the earlier ones only), the job panel stayed on "Pick a job" with blank counts, and no reason for the failure showed until he ran `dlpp job errors`.

## Scope

- `ui/plan_load_panel.py`: list each warning under the chips, before the approval box; the warning chip scrolls to and opens that list. After a run, emit the new job's ID.
- `ui/jobs_page.py`: `show_job(job_id)` reads the journal again and selects that job, so its counts, Errors tab and Review errors open on it.
- `ui/shell.py`: connect the panel's run to `show_job`.
- `ui/quick_load_view.py`: a failed run's line names the top error and its field, for example "Most failed with FIELD_INTEGRITY_EXCEPTION on BillingState. Review errors shows each row.".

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

- src/dataloaderpp/ui/plan_load_panel.py
- src/dataloaderpp/ui/jobs_page.py
- src/dataloaderpp/ui/jobs_view.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/quick_load_view.py
- tests/unit/*.py
- tests/gui/*.py
- docs/**

## Departures

- `src/dataloaderpp/ui/app.py`: the top error is read in the runner, where the job's send service and reconciler are open; the presenter only words it (`failure_line`).
- `tests/gui/test_app_quick_runner.py`: its fake send result gains `failed=0`, which the runner now reads, and a new case for a failed run.
- `src/dataloaderpp/ui/jobs_view.py`: needed no change; `show_job` uses the presenter's `refresh` and `select`.
- The tests are `tests/gui/test_load_after_a_run.py` (warnings and Job history together) and `tests/unit/test_failure_line.py`, not the three files planned.
- The warnings chip folds and opens the list, which shows by default, rather than only scrolling to it.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/gui/test_plan_load_warnings.py | The warnings are listed and the chip opens them | No list, chip does nothing |
| tests/gui/test_load_after_run.py | After a run, Job history lists and selects the new job with its counts | Not listed, "Pick a job" |
| tests/unit/test_quick_load_view.py | A failed run's line names the top error and field | Counts only |

## Done when

- [x] The bug as found no longer happens, and the tests above pass
- [ ] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit

## What changed from the plan

- The failure line reads "All 100 failed with FIELD_INTEGRITY_EXCEPTION on BillingState." when one error covers every failed row, "Most failed ... (60 rows)." when one holds more than half, and "30 of 100 failed ..., the largest group." otherwise; each ends "Review errors in Job history shows each row."
