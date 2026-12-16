# INT-037 gate run

Code in one commit: 88e3d0f. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 14, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 2,650 passed, 2 skipped (94 new). mypy strict, ruff, import contracts (7 kept), core branch coverage (99% total) and the secret scan green; `core/collections.py` and `application/jobs/collections.py` 100%, `connectors/salesforce/collections.py` 100%. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI. `check_scope`: 15 files changed, 0 out of scope; `scan_secrets`: 0 findings.

GitHub Actions: not run (spending limit since Dec 13; Venkat chose to keep building on local checks). INT-037 is listed in docs/delivery/ci-owed.md.

## Done when

- Insert, update and upsert, up to 200 per request, explicit allOrNone: `test_method_and_path_per_operation`, `test_request_holds_one_to_two_hundred_unique_rows`, `test_body_that_does_not_fit_the_target_is_never_sent` (allOrNone missing or different, wrong object, row count, missing Id or external ID), `test_target_refuses` (delete, upsert without a key), `test_target_from_settings_carries_all_or_none_and_headers`, `test_target_headers_go_with_the_request`.
- Contract tests for partial failure: `test_partial_failure_maps_each_answer_to_its_row`, `test_all_or_none_failure_marks_the_others_rolled_back`, `test_all_or_none_failure_answered_as_400_is_read_per_record`, `test_upsert_keeps_the_created_flag`, `test_update_answer_must_name_the_ids_sent`, and in the run `test_partial_failure_and_rollback`.
- Contract tests for errors: `test_refusal_of_the_whole_request_carries_only_status_and_code`, `test_refusal_without_a_readable_code`, `test_access_denied`, `test_outcome_in_doubt_is_unknown` (16 cases: timeout, reset, 5xx, redirect, unreadable or short answers, bad IDs, codes and flags), `test_update_answer_for_another_id_is_unknown`, `test_answer_larger_than_the_limit_is_unknown`.
- Never sent twice: `test_a_failed_send_is_never_retried`, `test_a_job_is_sent_only_once`, `test_a_crash_while_sending_recovers_as_unknown`, `test_an_unknown_outcome_stops_at_once_and_keeps_what_is_known`.
- Checks before sending: `test_a_bulk_job_is_refused`, `test_an_operation_other_than_the_plans_is_refused`, `test_requests_must_cover_every_row_once`.
- No value or Salesforce message in logs, errors or the journal: `tests/security/test_collections_no_values.py`, `test_log_has_ids_counts_and_codes_only`.
- Red run: `red-run.md`.

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Process] The code was drafted with the tests rather than after them; the red run was taken by setting the new modules aside, and every test was written against the intent's done-when list.
- [Spec] §11.3 says not to rely on response order. For Collections, order is the documented correlation and an insert has no other key; the count check and the update ID check guard it, and anything off becomes Unknown, never a guessed match.
- [Spec] Whether Salesforce answers an all-or-none failure with 200 or 400 is handled both ways, so the live run (Venkat's) does not depend on it.
- [Bugs] A refusal marks that request's rows failed with an `HTTP_<status>` code when Salesforce sent none; INT-040 groups by that code.
- [Security] The transport port carries only the content type and the two LDS-02 headers from the target; the target refuses any other header name and control characters in values.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
