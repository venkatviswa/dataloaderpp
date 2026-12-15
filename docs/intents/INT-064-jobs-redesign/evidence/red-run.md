# INT-064 red run

At e371e08 (before the change), with the new tests in place. Both files stop at collection: the presenter's state icons and the page's painted-row roles don't exist yet.

```
$ pytest -q tests/unit/test_ui_jobs_console.py tests/gui/test_jobs_redesign.py


==================================== ERRORS ====================================
_____________ ERROR collecting tests/unit/test_ui_jobs_console.py ______________
ImportError while importing test module '/home/user/dlpp-repo/tests/unit/test_ui_jobs_console.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
/root/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/lib/python3.14/importlib/__init__.py:88: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/unit/test_ui_jobs_console.py:14: in <module>
    from dataloaderpp.ui.jobs_view import (
E   ImportError: cannot import name 'STATE_ICONS' from 'dataloaderpp.ui.jobs_view' (/home/user/dlpp-repo/src/dataloaderpp/ui/jobs_view.py)
_______________ ERROR collecting tests/gui/test_jobs_redesign.py _______________
ImportError while importing test module '/home/user/dlpp-repo/tests/gui/test_jobs_redesign.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
/root/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/lib/python3.14/importlib/__init__.py:88: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/gui/test_jobs_redesign.py:31: in <module>
    from dataloaderpp.ui.jobs_page import (
E   ImportError: cannot import name 'CHIP_ROLE' from 'dataloaderpp.ui.jobs_page' (/home/user/dlpp-repo/src/dataloaderpp/ui/jobs_page.py)
=========================== short test summary info ============================
ERROR tests/unit/test_ui_jobs_console.py
ERROR tests/gui/test_jobs_redesign.py
!!!!!!!!!!!!!!!!!!! Interrupted: 2 errors during collection !!!!!!!!!!!!!!!!!!!!
2 errors in 0.39s
```
