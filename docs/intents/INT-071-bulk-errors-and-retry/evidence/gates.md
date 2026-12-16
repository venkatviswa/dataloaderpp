# INT-071 gate run

Code in one commit: 469a9e7. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 16, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 5,282 passed, 2 skipped, 5 deselected (13 new). mypy strict on Linux, and with `--platform win32` and `--platform darwin`, all clean. ruff, import contracts (the window's uploads port reads the cached schema through the composition root), core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check: 21 files changed, 0 out of scope. Secret scan from 67dc670: 0 findings.

GitHub Actions: Gate run 49696664334 on c500ff5 (pushed on Venkat's "Yes", Dec 16) green on all five jobs: full gate on Linux, Windows and macOS, headless CLI on Linux and Windows.

No new library, no new icon file. No Salesforce call.

## Done when

- An ended Bulk job shows its error groups and records: `tests/unit/test_ui_jobs_view.py::test_an_ended_bulk_job_shows_its_error_groups_records_and_counts`; the reconciliation by key from the rebuilt upload: `tests/unit/test_bulk_rebuild.py::test_the_rebuilt_upload_is_the_one_that_was_sent`, `::test_the_rebuilt_upload_reconciles_a_partial_bulk_job_by_key`.
- Create retry table works for a Bulk job: `tests/unit/test_bulk_rebuild.py::test_a_failed_bulk_row_makes_a_retry_table_and_no_job`, `tests/unit/test_ui_jobs_view.py::test_a_bulk_retry_makes_a_table_of_the_failed_and_unsent_rows`, `tests/gui/test_jobs_page.py::test_a_failed_bulk_job_shows_its_errors_and_makes_a_retry_table`.
- A rebuild that differs from what was sent is refused with a plain reason: `tests/unit/test_bulk_rebuild.py::test_an_upload_that_no_longer_matches_what_was_sent_is_refused`, `::test_a_collections_job_has_no_upload_to_rebuild`, `::test_a_bulk_job_that_bound_no_payload_is_refused`; on the page: `tests/unit/test_ui_jobs_view.py::test_a_refused_rebuild_shows_its_reason_and_offers_no_retry`; the window's port: `tests/gui/test_app_quick_runner.py::test_bulk_uploads_describe_from_the_schema_saved_for_the_plans_target`, `::test_bulk_uploads_refuse_when_the_environment_was_never_bound`.
- Red run: `red-run.md`. Screens: `screenshots/`.
