# INT-041 red run

Tests and fixtures were written before any code (commit 2efdab7 holds the intent only). Run on Dec 13, 2026:

```text
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/security/test_advisor_read_only.py:11: in <module>
    from dataloaderpp.application.advisor import AdvisorService
E   ModuleNotFoundError: No module named 'dataloaderpp.application.advisor'
=========================== short test summary info ============================
ERROR tests/unit/test_core_advisor.py
ERROR tests/unit/test_advisor_service.py
ERROR tests/unit/test_cli_advise.py
ERROR tests/security/test_advisor_read_only.py
!!!!!!!!!!!!!!!!!!! Interrupted: 4 errors during collection !!!!!!!!!!!!!!!!!!!!
4 errors in 1.08s
```
