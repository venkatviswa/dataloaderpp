# INT-039 gate run

Code in one commit: 7eb3763. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 13, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 2,467 passed, 2 skipped (61 new). mypy strict, ruff, import contracts (7 kept), core branch coverage and the secret scan green; `core/bulk_query.py` 100%, `connectors/salesforce/bulk_query.py` 98%, `application/bulk_query/service.py` 97%. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run. GitHub stopped starting jobs on Dec 13 (spending limit), and Venkat chose to keep building on local checks; INT-039 is listed in docs/delivery/ci-owed.md.

## Done when

- A query job's pages become one workspace table with the header once, as a restricted source and table pair: `test_job_runs_to_a_workspace_table` (`tests/unit/test_bulk_query_service.py`).
- query and queryAll reach Salesforce by name: `test_create_posts_the_job` (`tests/unit/test_bulk_query_client.py`), `test_query_all_is_passed_on`.
- Failed, aborted and timed-out jobs store nothing, and a timeout aborts the job: `test_failed_job_stores_nothing`, `test_aborted_job_is_reported`, `test_timeout_aborts_the_job`.
- Partial or mismatched results are refused before storing: `test_counts_must_add_up`, `test_a_page_with_another_header_is_refused`, `test_page_limit`.
- Only query job paths and methods are used; errors and logs never quote the SOQL or a value: `tests/security/test_bulk_query_read_only.py`, `test_log_carries_ids_and_counts_never_the_query`, `test_refusal_names_the_salesforce_error_code_only`.
- Contract tests for the job and page answers: `test_status_reads_state_and_records`, `test_pages_follow_the_locator`, `test_malformed_status_is_refused_without_quoting`, `test_malformed_page_headers_are_refused`.
- Red run: `red-run.md`.

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] The answer shapes follow Salesforce's documented Bulk 2.0 query answers; they are checked against a real org when the live tests run (Developer Edition, Venkat's sign-up).
- [Spec] Query jobs are not yet counted in the budget estimate (out of scope; with the read-path plans).
- [Bugs] A page that does not end with a line break gets one, so the next page's first row never joins it.
- [Bugs] The import still reads the joined file whole, as every import does; the 256 MiB page cap bounds each page.
- [Security] The SOQL travels only in the create request's body; errors carry Salesforce's error code only, never its message, which can quote the query.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
