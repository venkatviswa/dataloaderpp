# INT-040 red run

The tests were written before the code. On Dec 14, 2026, before any INT-040 source file existed, the four new test files were run:

```text
tests/security/test_reconcile_no_values.py:16: in <module>
    from dataloaderpp.core.reconcile import (
E   ModuleNotFoundError: No module named 'dataloaderpp.core.reconcile'
ERROR tests/unit/test_core_reconcile.py
ERROR tests/unit/test_engine_retry.py
ERROR tests/unit/test_reconcile_service.py
ERROR tests/security/test_reconcile_no_values.py
!!!!!!!!!!!!!!!!!!! Interrupted: 4 errors during collection !!!!!!!!!!!!!!!!!!!!
4 errors in 0.90s
```

All four fail at import because `core/reconcile.py`, `engines/retry.py` and `ReconcileService` do not exist yet.
