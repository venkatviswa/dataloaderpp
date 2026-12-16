# INT-045 gate run

Code in one commit: 2980fa8. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 14, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 2,886 passed, 2 skipped (33 new). mypy strict, ruff, import contracts (7 kept), core branch coverage (99% total) and the secret scan green; `cli/commands/plans.py` 100%, `cli/commands/jobs.py` 99%. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI. `check_scope`: 8 files changed, 0 out of scope; `scan_secrets`: 0 findings.

GitHub Actions: not run (spending limit since Dec 13; Venkat chose to keep building on local checks). INT-045 is listed in docs/delivery/ci-owed.md.

## Done when (from the intent's scope and tests-first table)

- Plan list and show: `test_list_in_text_and_json`, `test_list_of_a_workspace_with_no_plans`, `test_show_in_text_and_json`, `test_list_marks_an_approved_plan`, `test_an_unknown_plan_is_refused`.
- Approve at a terminal (CLI-05): `test_approve_with_the_phrase_at_a_terminal`, `test_approve_in_json_prints_one_document`, `test_an_unknown_user_name_is_recorded_as_such`.
- Nothing recorded without a matching phrase (AC-32): `test_a_wrong_phrase_records_nothing`, `test_an_empty_answer_records_nothing`, `test_without_a_terminal_nothing_is_asked_or_recorded`, `test_an_archived_workspace_is_refused_before_asking`.
- Only a person approves: `tests/security/test_cli_approval_needs_a_person.py` (`test_no_flag_approves`, `test_piped_input_never_approves`).
- Job list and show: `test_list_in_text_and_json`, `test_list_with_no_jobs`, `test_show_in_text_and_json`, `test_a_bulk_job_can_be_listed_and_shown`, `test_an_unknown_job_is_refused`.
- Errors: `test_errors_in_text_and_json`, `test_errors_of_a_clean_job`, `test_errors_of_a_job_that_has_not_ended`.
- Retry: `test_retry_makes_a_table_of_the_safe_rows`, `test_retry_with_codes_holds_other_failures`, `test_nothing_to_retry_is_refused`.
- Bulk waits on connecting: `test_a_bulk_job_needs_a_connection` (errors and retry).
- No record value in output: `test_plan_output_holds_no_record_value`, `test_job_output_holds_no_record_value`.
- Plan create and run: not in this part; they follow INT-023.
- Red run: `red-run.md`.

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] CLI-05 is met for approval and inspection only; create and run are part 2 after INT-023, because a plan's org ID, binding and profile must come from a verified connection, not from typed options. Recorded in intent.md and design.md.
- [Bugs] `plan list` opens each plan's view to show its target and approval state, one read per plan. Workspaces hold few plans; fine for MVP.
- [Security] The approval prompt goes to stderr and the result to stdout, so `--json` output stays one document. The phrase is the start of the plan hash (and the alias for production), not a secret. The approver is the OS user name, capped at 200 characters.
- [Process] Tests were written first and the red run taken before either command existed. No departures; `_shared.py` was added to Files that change after the scope check named it.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
