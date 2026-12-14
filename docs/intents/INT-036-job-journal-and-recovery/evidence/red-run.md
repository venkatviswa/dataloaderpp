# INT-036 red run

Tests were written before any code (commit 65f4b93 holds the intent only). Run on Dec 14, 2026:

```text
E   ModuleNotFoundError: No module named 'dataloaderpp.core.journal'
=========================== short test summary info ============================
ERROR tests/unit/test_core_journal.py
ERROR tests/unit/test_job_store.py
ERROR tests/unit/test_job_service.py
ERROR tests/integration/test_job_recovery.py
ERROR tests/security/test_journal_no_values.py
!!!!!!!!!!!!!!!!!!! Interrupted: 5 errors during collection !!!!!!!!!!!!!!!!!!!!
5 errors in 0.58s
```
