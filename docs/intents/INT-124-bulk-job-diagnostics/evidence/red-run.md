# INT-124 red run

Dec 20, 2026, at local commit dead947, before any source change. The new and changed tests were written first and run against that source:

```
PYTHONPATH=. QT_QPA_PLATFORM=offscreen uv run --frozen pytest -q -p no:randomly \
  tests/unit/test_bulk_ingest_client.py tests/unit/test_bulk_query_client.py \
  tests/unit/test_salesforce_transport.py tests/unit/test_core_advisor.py \
  tests/unit/test_bulk_ingest_run.py tests/unit/test_cli_jobs.py \
  tests/security/test_job_diagnosis_no_values.py
```

Three files stopped at collection, because the name they import did not exist yet:

```
E   ImportError: cannot import name 'JobDiagnostics' from 'dataloaderpp.core.bulk_ingest'
ERROR tests/unit/test_bulk_ingest_run.py
ERROR tests/unit/test_cli_jobs.py
ERROR tests/security/test_job_diagnosis_no_values.py
```

The parsing, transport and Advisor cases failed on what was missing:

```
E   AttributeError: 'IngestJob' object has no attribute 'diagnostics'      (6 cases)
E   AttributeError: 'QueryJob' object has no attribute 'diagnostics'       (2 cases)
E   KeyError: 'Sforce-Call-Options'                                        (transport)
E   AttributeError: module 'dataloaderpp.core.advisor' has no attribute 'job_hints'  (7 cases)
18 failed, 131 passed, 3 errors in 6.77s
```

Three fixes to my own new tests came after the code existed, and changed no expectation of the code:

- The download test's fake reply returned its whole body on every read, so the copy loop never ended; it now returns the body once, as a real reply does.
- The query test "without diagnostics" used the saved `job-complete.json`, which in fact carries `retries: 0` and `totalProcessingTime: 334`. It now checks that those read as 0 and 334, so a real zero stays a zero.
- The security test's first reply used a job ID the fake's later replies did not match; it now opens the job the way the existing no-values test does.

## Part b: the Jobs card (Dec 20, after Venkat's "Build it" on board 28)

Run at aea2513 with only the two new test files added:

```
$ PYTHONPATH=. QT_QPA_PLATFORM=offscreen uv run --frozen pytest -q -p no:randomly \
    tests/unit/test_ui_job_diagnosis.py tests/gui/test_jobs_diagnosis.py
E   ImportError: cannot import name 'BLANK' from 'dataloaderpp.ui.jobs_view'
ERROR tests/unit/test_ui_job_diagnosis.py
ERROR tests/gui/test_jobs_diagnosis.py
2 errors in 0.45s
```

After the change: 10 passed, and the existing Jobs page tests (28) still pass.
