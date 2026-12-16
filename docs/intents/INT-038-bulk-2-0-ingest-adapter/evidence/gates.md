# INT-038 gate run

Code in one commit: 0b26d92. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 14, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 2,760 passed, 2 skipped (110 new). mypy strict, ruff, import contracts (7 kept), core branch coverage (99% total) and the secret scan green; `core/bulk_ingest.py`, `connectors/salesforce/bulk_ingest.py` and `application/jobs/bulk_ingest.py` 100%. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI. `check_scope`: 18 files changed, 0 out of scope; `scan_secrets`: 0 findings.

GitHub Actions: not run (spending limit since Dec 13; Venkat chose to keep building on local checks). INT-038 is listed in docs/delivery/ci-owed.md.

## Done when (from the intent's scope and tests-first table)

- Target from job properties, with refusals (delete, hard delete, upsert without a key, a key on another operation, JSON, an unknown delimiter, an assignment rule on another object, a bad object name, an unknown key, no object): `test_target_from_properties_round_trips`, `test_target_defaults_to_comma_and_lf`, `test_target_refuses_properties`.
- Upload limits and fit: `test_upload_size_limit`, `test_upload_that_fits_passes`, `test_upload_that_does_not_fit_is_refused` (record count, `Id` on insert, no `Id` on update, no external ID on upsert, line ending both ways, UTF-8, broken CSV); in the run `test_upload_must_fit_the_target`, `test_a_plan_needing_more_than_one_job_is_refused`.
- Client paths, methods, bodies and headers: `test_create_posts_the_job_properties`, `test_upload_puts_the_csv`, `test_close_and_abort_patch_the_state`, `test_status_reads_the_counts`, `test_results_are_read_as_sent`; the job must be Open: `test_create_must_return_an_open_job`; job IDs checked before a path: `test_job_id_checked_before_a_path`.
- Client errors: `test_refusal_carries_only_status_and_code`, `test_refusal_without_a_readable_code`, `test_access_denied`, `test_no_usable_answer` (12 cases: timeout, reset, 5xx, redirect, unreadable, wrong shape, unknown state, bad ID, counts as text, as booleans, failed over processed), `test_answer_too_long_to_read`, `test_result_larger_than_the_limit_is_refused`, `test_upload_without_an_answer_is_never_retried`.
- Checks before sending and one submit: `test_a_collections_job_is_refused`, `test_an_operation_other_than_the_plans_is_refused`, `test_upload_must_cover_every_row_once`, `test_a_job_is_sent_only_once`.
- Each failure step and its ending: `test_create_that_fails_ends_failed_with_every_row_unprocessed` (refused, denied, no answer), `test_upload_that_fails_aborts_and_ends_failed`, `test_abort_that_fails_still_ends_failed`, `test_close_that_is_refused_aborts`, `test_unanswered_close_with_the_job_still_open_aborts`, `test_unanswered_close_with_the_job_started_is_watched`; the new step: `test_submit_refused_goes_to_unknown_from_submitting_only`.
- Watch to complete, failed and aborted: `test_partial_job_keeps_salesforce_files`, `test_all_saved_succeeds`, `test_a_job_salesforce_ended_is_collected`.
- Timeout and lost status leave Running; resume: `test_wait_that_runs_out_leaves_the_job_running`, `test_status_without_an_answer_leaves_the_job_running`, `test_resume_a_running_job`, `test_resume_a_job_that_finished_while_away`, and the refusals `test_resume_refuses_*`.
- Collection resumed without duplicates; counts and outcomes: `test_collection_that_stops_halfway_resumes_without_duplicates`, `test_result_too_large_leaves_the_job_collecting`, `test_unreadable_result_file_leaves_the_job_collecting`, `test_counts_that_do_not_add_up_end_unknown`, `test_count_records`.
- No record value in logs, errors or the journal: `tests/security/test_bulk_ingest_no_values.py`, `test_log_events_carry_ids_states_and_counts`.
- Red run: `red-run.md`.

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] The intent lists "largest result file" under `IngestPolicy`; it lives on the client instead (`max_result_bytes`, default `MAX_RESULT_BYTES`), because only the client reads result files. Recorded in design.md.
- [Bugs] A refused or unanswered create moves through Unknown before ending Failed, so the journal shows exactly what happened; recovery after a crash at that point reconciles it the same way.
- [Bugs] Result files are counted with Python's CSV reader and its default field size limit (131,072 characters). A result field longer than that (only a Long Text Area at its very maximum, quoted) would read as an unreadable file and leave the job Collecting for resume rather than miscount. Worth revisiting in INT-040.
- [Security] Error texts carry the HTTP status and Salesforce's error code only; Salesforce's message and every record value stay in the restricted result files. The job ID is pattern-checked before any path is built.
- [Process] Tests were written first and the red run taken before any INT-038 source file existed.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
