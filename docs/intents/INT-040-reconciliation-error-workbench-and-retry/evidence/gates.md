# INT-040 gate run

Code in one commit: 3e15ccc. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 14, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 2,853 passed, 2 skipped (93 new). mypy strict, ruff, import contracts (7 kept), core branch coverage (99% total) and the secret scan green; `core/reconcile.py`, `engines/retry.py` and `application/jobs/reconcile.py` 100%. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI. `check_scope`: 10 files changed, 0 out of scope; `scan_secrets`: 0 findings.

GitHub Actions: not run (spending limit since Dec 13; Venkat chose to keep building on local checks). INT-040 is listed in docs/delivery/ci-owed.md.

## Done when (from the intent's scope and tests-first table)

- Contracts: `test_a_committed_row_carries_its_record_id`, `test_only_an_unknown_row_can_be_ambiguous`, `test_a_row_without_errors_is_not_failed`, `test_row_errors_hold_codes_and_api_names_only`, `test_a_reconciliation_has_every_row_once`, `test_counts_cover_every_outcome`.
- Collections files to row outcomes: `test_collections_files_give_one_outcome_per_row`, `test_collections_errors_keep_their_own_fields`, `test_a_collections_row_not_planned_is_counted_not_assigned`, `test_a_collections_row_answered_twice_is_unknown`, `test_no_files_leaves_every_row_unknown`, `test_an_unreadable_collections_file_is_refused` (7 cases), `test_planned_rows_are_unique_and_positive`.
- Bulk matching by key, never by order: `test_bulk_insert_matches_whole_rows_in_any_order`, `test_bulk_headers_match_without_case`, `test_bulk_update_matches_on_the_first_15_characters_of_the_id`, `test_bulk_upsert_matches_on_the_external_id_without_case`, `test_bulk_results_use_the_jobs_delimiter`, `test_the_apps_own_unprocessed_file_is_read_by_row_number`.
- Ambiguous, unmatched and missing rows: `test_identical_insert_rows_are_ambiguous_and_unknown`, `test_bulk_update_with_a_blank_id_is_ambiguous`, `test_a_row_answered_twice_by_bulk_is_unknown`, `test_a_bulk_result_row_with_no_input_row_is_counted`, `test_an_empty_bulk_file_answers_nothing`; refusals `test_an_unreadable_bulk_file_is_refused` (5 cases), `test_a_bulk_result_row_with_the_wrong_number_of_values_is_refused`, `test_a_bulk_upload_must_hold_one_record_per_row`, `test_an_unreadable_bulk_upload_is_refused`, `test_a_bulk_upload_must_have_its_key_column`.
- `sf__Error` codes and fields: `test_sf_error_gives_code_and_field_names_only` (5 cases), `test_an_sf_error_without_a_code_gives_none`, `test_a_failure_without_a_code_is_failed_with_no_errors`.
- Error groups: `test_errors_are_grouped_by_field_and_code_largest_first`, `test_a_row_is_counted_once_per_group`, `test_an_error_group_lists_only_the_first_rows`, `test_errors_are_grouped_for_the_job`.
- Retry selection and codes: `test_retry_takes_only_rows_certainly_not_saved`, `test_retry_can_pick_failures_by_code`, `test_retry_codes_must_be_error_codes`.
- Engine: `test_table_rows_are_the_input_row_numbers_in_table_order`, `test_a_table_without_usable_row_numbers_is_refused`, `test_select_rows_keeps_only_the_chosen_rows_and_their_numbers`, `test_select_rows_replaces_an_old_target`, `test_select_rows_needs_row_numbers`.
- Service: job must have ended `test_a_job_that_has_not_ended_is_refused`; inputs `test_a_collections_job_takes_no_upload`, `test_a_bulk_job_needs_its_target_and_upload`, `test_a_bulk_upload_must_hold_the_plan_tables_rows`, `test_a_bulk_target_must_have_the_plans_operation`, `test_a_job_with_two_files_of_one_kind_is_refused`, `test_a_plan_whose_table_is_gone_is_refused`; reconcile `test_a_collections_job_is_reconciled_from_its_files`, `test_a_lost_answer_leaves_its_rows_unknown`, `test_a_bulk_job_is_reconciled_by_key`.
- Retry table: `test_a_retry_table_holds_only_the_safe_rows` (a table plans accept, parent the plan's table, step `retry/1`), `test_a_retry_can_take_only_chosen_codes`, `test_unknown_rows_are_never_retried`, `test_a_bulk_retry_holds_the_failed_and_unprocessed_rows`, `test_nothing_to_retry_makes_no_table`, `test_a_retry_in_an_archived_workspace_is_refused`, `test_a_retry_table_is_stamped_in_utc_by_default`; a new plan needs approval (AC-12): `test_a_retry_table_needs_a_new_plan_and_a_new_approval`.
- No record value in logs, errors or results: `tests/security/test_reconcile_no_values.py`, `test_logs_carry_ids_and_counts`.
- Red run: `red-run.md`.

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] Insert rows are matched by every uploaded value because Salesforce returns nothing else for them; identical insert rows are held back as ambiguous. A user who needs them retried can dedupe or add a distinguishing column first. Recorded in design.md.
- [Bugs] Python's CSV field size limit (131,072 characters) is kept: a longer field refuses the reconciliation rather than guessing. Same choice as INT-038's counting.
- [Bugs] Upsert keys are compared without case. Two upload rows that differ only in case become ambiguous and are held back, which errs on the safe side for case-sensitive external IDs.
- [Security] `sf__Error` field names are kept only when every name is an API name; Salesforce messages are never read or kept. Error texts name no value; the security tests plant values in every refused column.
- [Process] Tests were written first and the red run taken before any INT-040 source file existed. The `is_table` change in `application/transforms/service.py` is the one declared departure.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
