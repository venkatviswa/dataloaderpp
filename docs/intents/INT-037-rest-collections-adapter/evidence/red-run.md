# INT-037 red run

The four new test files were run on Dec 14, 2026 with the three new modules (`core/collections.py`, `connectors/salesforce/collections.py`, `application/jobs/collections.py`) set aside and `application/jobs/__init__.py` at its INT-036 state. The code was drafted alongside the tests in this intent, so this run was taken by removing it rather than before it existed:

```text
E   ImportError: cannot import name 'CollectionsRun' from 'dataloaderpp.application.jobs'
=========================== short test summary info ============================
ERROR tests/unit/test_core_collections.py
ERROR tests/unit/test_collections_client.py
ERROR tests/unit/test_collections_run.py
ERROR tests/security/test_collections_no_values.py
!!!!!!!!!!!!!!!!!!! Interrupted: 4 errors during collection !!!!!!!!!!!!!!!!!!!!
4 errors in 0.82s
```
