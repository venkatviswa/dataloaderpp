# INT-034 red run

Tests and golden files were written before any code (commit 9c34c48 holds the intent only). Run on Dec 13, 2026:

```text
Hint: make sure your test modules/packages have valid Python names.
Traceback:
/root/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/lib/python3.14/importlib/__init__.py:88: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/unit/test_preflight_engine.py:12: in <module>
    from dataloaderpp.core.load_settings import TimeZoneUnknownError
E   ModuleNotFoundError: No module named 'dataloaderpp.core.load_settings'
=========================== short test summary info ============================
ERROR tests/unit/test_core_load_settings.py
ERROR tests/unit/test_load_values.py
ERROR tests/unit/test_serialization_engine.py
ERROR tests/unit/test_preflight_engine.py
!!!!!!!!!!!!!!!!!!! Interrupted: 4 errors during collection !!!!!!!!!!!!!!!!!!!!
4 errors in 0.96s
tests/unit/test_core_preflight.py:23: AssertionError
=========================== short test summary info ============================
FAILED tests/unit/test_core_preflight.py::test_every_check_has_a_readiness_and_none_is_unknown
1 failed, 7 passed in 0.50s
```

The three new test modules and the extended preflight tests fail to import (`dataloaderpp.core.load_settings` does not exist), and the row-check count test finds 19 checks where 21 are expected.
