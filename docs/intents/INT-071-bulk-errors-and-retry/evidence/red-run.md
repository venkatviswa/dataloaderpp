# INT-071 red run

The new tests run on the working tree before the change, with only `ReconcileUploadChangedError` added to `core/reconcile.py` so the test modules import. There is no `SendService.rebuild_bulk` and `JobsPresenter` takes no uploads port, so every new test fails. The renamed test for a window with no uploads port passes, because that note is unchanged behaviour.

```text
E           AttributeError: 'SendService' object has no attribute 'rebuild_bulk'
E       TypeError: JobsPresenter.__init__() takes 5 positional arguments but 6 were given
FAILED tests/gui/test_jobs_page.py::test_a_failed_bulk_job_shows_its_errors_and_makes_a_retry_table
FAILED tests/unit/test_bulk_rebuild.py::test_a_bulk_job_that_bound_no_payload_is_refused
FAILED tests/unit/test_bulk_rebuild.py::test_a_collections_job_has_no_upload_to_rebuild
FAILED tests/unit/test_bulk_rebuild.py::test_a_failed_bulk_row_makes_a_retry_table_and_no_job
FAILED tests/unit/test_bulk_rebuild.py::test_an_upload_that_no_longer_matches_what_was_sent_is_refused
FAILED tests/unit/test_bulk_rebuild.py::test_the_rebuilt_upload_is_the_one_that_was_sent
FAILED tests/unit/test_bulk_rebuild.py::test_the_rebuilt_upload_reconciles_a_partial_bulk_job_by_key
FAILED tests/unit/test_ui_jobs_view.py::test_a_bulk_retry_makes_a_table_of_the_failed_and_unsent_rows
FAILED tests/unit/test_ui_jobs_view.py::test_a_refused_rebuild_shows_its_reason_and_offers_no_retry
FAILED tests/unit/test_ui_jobs_view.py::test_a_running_bulk_job_is_not_rebuilt
FAILED tests/unit/test_ui_jobs_view.py::test_an_ended_bulk_job_shows_its_error_groups_records_and_counts
11 failed, 22 passed in 4.65s
```

The two `BulkUploads` tests in `tests/gui/test_app_quick_runner.py` were written with the port, after this run.
