# INT-044 part 1: red run

The three new test files run against the base ccc0a47 (worktree, tests copied in, PYTHONPATH at the worktree), before any Quick Load code existed. All three fail to import: the module does not exist yet. A fourth failure was seen on the working tree before the exit codes were added (test_every_refusal_has_an_exit_code, KeyError quick_load_needs_workbench).

```text
/root/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/lib/python3.14/importlib/__init__.py:88: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/security/test_quick_load_gates.py:21: in <module>
    from dataloaderpp.core.quick_load import QuickLoadStrictPrivacyError, QuickTarget
E   ModuleNotFoundError: No module named 'dataloaderpp.core.quick_load'
=========================== short test summary info ============================
ERROR tests/unit/test_core_quick_load.py
ERROR tests/unit/test_quick_load_service.py
ERROR tests/security/test_quick_load_gates.py
!!!!!!!!!!!!!!!!!!! Interrupted: 3 errors during collection !!!!!!!!!!!!!!!!!!!!
3 errors in 0.88s
```
