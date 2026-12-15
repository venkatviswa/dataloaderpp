# INT-057 red run

At 7509745 (before the change), with the new and changed tests copied in:

```
$ pytest -q tests/unit/test_ui_home_view.py tests/unit/test_ui_home_presenter.py tests/gui/test_home.py tests/gui/test_shell.py
ImportError while importing test module '/tmp/red057/tests/unit/test_ui_home_presenter.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
/root/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/lib/python3.14/importlib/__init__.py:88: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/unit/test_ui_home_presenter.py:18: in <module>
    from dataloaderpp.ui.home_view import QuickImportFileError, Step, StepState
E   ModuleNotFoundError: No module named 'dataloaderpp.ui.home_view'
___________________ ERROR collecting tests/gui/test_home.py ____________________
ImportError while importing test module '/tmp/red057/tests/gui/test_home.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
/root/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/lib/python3.14/importlib/__init__.py:88: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/gui/test_home.py:22: in <module>
    from dataloaderpp.ui.home_view import StepState
E   ModuleNotFoundError: No module named 'dataloaderpp.ui.home_view'
=========================== short test summary info ============================
ERROR tests/unit/test_ui_home_view.py
ERROR tests/unit/test_ui_home_presenter.py
ERROR tests/gui/test_home.py
!!!!!!!!!!!!!!!!!!! Interrupted: 3 errors during collection !!!!!!!!!!!!!!!!!!!!
3 errors in 0.61s

$ pytest -q tests/gui/test_shell.py
FAILED tests/gui/test_shell.py::test_new_workspace_is_created_and_opened - As...
FAILED tests/gui/test_shell.py::test_quick_offline_import_needs_the_import_service
2 failed, 14 passed in 4.49s
```
