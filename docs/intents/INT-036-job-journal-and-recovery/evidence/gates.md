# INT-036 gate run

Code in one commit: 7b3f68a. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 14, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 2,556 passed, 2 skipped (89 new). mypy strict, ruff, import contracts (7 kept), core branch coverage and the secret scan green; `core/journal.py` 100%, `application/jobs/service.py` 98%. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI. `check_scope`: 15 files changed, 0 out of scope; `scan_secrets`: 0 findings.

GitHub Actions: not run. GitHub stopped starting jobs on Dec 13 (spending limit), and Venkat chose to keep building on local checks; INT-036 is listed in docs/delivery/ci-owed.md.

## Done when

- Job state machine with an unknown-outcome state: `tests/unit/test_core_journal.py` (`test_outcome_rules`, `test_illegal_move_raises_the_transition_error`, `test_end_states_have_no_next_step_in_the_journal`) and `tests/unit/test_job_service.py` (`test_happy_path_to_succeeded`, `test_finish_outcomes`, `test_response_lost_goes_to_unknown`, `test_cancel_paths`, `test_unknown_after_missing_evidence_can_be_reconciled`).
- Recovery after a forced stop: `tests/integration/test_job_recovery.py` kills a child process with `os._exit` during Submitting and while Running; a new process recovers Unknown (reconcile) and Running (resume monitoring, handle kept). Also `test_recover_after_a_stop`.
- No automatic resubmit: `test_no_journal_path_leads_back_to_a_submission`, `test_begin_submit_only_once` (five stages), `test_recovered_jobs_cannot_be_resubmitted`, and both integration tests.
- Only an approved, unchanged plan opens a job: `test_start_without_an_approval_is_refused`, `test_start_when_the_plan_changed_is_refused`, `test_job_needs_a_stored_plan_and_approval`.
- Interim storage rule for result files: `test_store_result_keeps_a_restricted_artifact` (RAW_RESTRICTED, file 0400 in the owner-only 0700 workspace), `test_results_go_with_delete_on_close`, `test_results_only_while_collecting`.
- Journal rows never deleted or updated, a taken step refused: `tests/unit/test_job_store.py`.
- No record value in state, logs or errors: `tests/security/test_journal_no_values.py`, `test_log_has_ids_states_and_counts_only`.
- Red run: `red-run.md`.

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] §11.2 draws Partial and Failed back to Draft; the journal treats them as end states and leaves the retry to a new plan (INT-040), which matches "create new retry plan" and keeps T-09 simple.
- [Spec] A REST Collections request has no server job ID; INT-037 decides what it keeps as the remote handle (the pattern allows a local request reference).
- [Bugs] `recover` reads every job in the workspace; journals stay small (one row per step), so this is fine for the MVP.
- [Bugs] The sequence check runs inside `BEGIN IMMEDIATE`, so the insert's own conflict branch is a second guard that the tests reach only through a repeated job ID.
- [Security] Result files hold record values and are stored only as restricted artifacts; `state.sqlite` gets their ID, kind and row count. The test scans the state file's bytes for the synthetic values.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
