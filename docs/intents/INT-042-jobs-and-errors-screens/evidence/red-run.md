# INT-042 red run

Run on the base commit d216eb1 (before any INT-042 source change), Dec 15 2026 04:40 UTC.

```
$ pytest tests/unit/test_bulk_cancel.py tests/unit/test_job_reveal.py tests/unit/test_ui_jobs_view.py tests/gui/test_jobs_page.py
ImportError while importing test module '/home/user/dlpp-repo/tests/gui/test_jobs_page.py'.
E   ModuleNotFoundError: No module named 'dataloaderpp.ui.jobs_page'
ERROR tests/unit/test_job_reveal.py
ERROR tests/unit/test_ui_jobs_view.py
ERROR tests/gui/test_jobs_page.py
!!!!!!!!!!!!!!!!!!! Interrupted: 3 errors during collection !!!!!!!!!!!!!!!!!!!!

$ pytest tests/unit/test_bulk_cancel.py
E           dataloaderpp.core.bulk_ingest.IngestInputError: Only a Running or Collecting Bulk job can be resumed.
FAILED tests/unit/test_bulk_cancel.py::test_cancel_requested_while_watching_aborts_once_then_collects
FAILED tests/unit/test_bulk_cancel.py::test_a_failed_abort_keeps_watching_until_the_job_ends
FAILED tests/unit/test_bulk_cancel.py::test_resume_a_job_whose_cancel_was_asked_while_away
3 failed, 1 passed in 1.27s
```

The reveal, presenter and page tests fail at import: `RevealedRows`, `read_rows`, `ui.jobs_view` and `ui.jobs_page` do not exist. Three of the four cancel tests fail because the Bulk runner never reads Cancel requested and refuses to resume a job in that state; the fourth (no cancel, no abort) passes on the base, as it should.
