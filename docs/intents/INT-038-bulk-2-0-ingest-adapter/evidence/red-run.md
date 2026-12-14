# INT-038 red run

The tests were written before the code. On Dec 14, 2026, before any INT-038 source file existed, the four new test files and the new `submit_refused` test were run:

```text
E   ModuleNotFoundError: No module named 'dataloaderpp.core.bulk_ingest'
E   ModuleNotFoundError: No module named 'dataloaderpp.connectors.salesforce.bulk_ingest'
E   ImportError: cannot import name 'BulkIngestRun' from 'dataloaderpp.application.jobs'
E   ImportError: cannot import name 'BulkIngestRun' from 'dataloaderpp.application.jobs'
ERROR tests/unit/test_core_bulk_ingest.py
ERROR tests/unit/test_bulk_ingest_client.py
ERROR tests/unit/test_bulk_ingest_run.py
ERROR tests/security/test_bulk_ingest_no_values.py
!!!!!!!!!!!!!!!!!!! Interrupted: 4 errors during collection !!!!!!!!!!!!!!!!!!!!
4 errors in 0.87s
E       AttributeError: 'JobService' object has no attribute 'submit_refused'
FAILED tests/unit/test_job_service.py::test_submit_refused_goes_to_unknown_from_submitting_only
1 failed in 0.75s
```

The four new files fail at import because `core/bulk_ingest.py`, `connectors/salesforce/bulk_ingest.py` and `BulkIngestRun` do not exist yet; the job service test fails because `JobService` has no `submit_refused`.
