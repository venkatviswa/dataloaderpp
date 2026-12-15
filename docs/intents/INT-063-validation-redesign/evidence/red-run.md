# INT-063 red run

At 72519d2 (before the change), with the new tests in place. Both files stop at collection: the presenter's share words and the distribution bar don't exist yet. The GUI test then imported `DistributionBar` from the `dataloaderpp.ui.grid` package; it now imports it from `dataloaderpp.ui.grid.bars`, where the bar lives beside `MetricBar`.

```
$ pytest -q tests/unit/test_ui_validation_summary.py tests/gui/test_validation_redesign.py

==================================== ERRORS ====================================
__________ ERROR collecting tests/unit/test_ui_validation_summary.py ___________
ImportError while importing test module '/home/user/dlpp-repo/tests/unit/test_ui_validation_summary.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
/root/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/lib/python3.14/importlib/__init__.py:88: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/unit/test_ui_validation_summary.py:13: in <module>
    from dataloaderpp.ui.validation_view import (
E   ImportError: cannot import name 'share_words' from 'dataloaderpp.ui.validation_view' (/home/user/dlpp-repo/src/dataloaderpp/ui/validation_view.py)
____________ ERROR collecting tests/gui/test_validation_redesign.py ____________
ImportError while importing test module '/home/user/dlpp-repo/tests/gui/test_validation_redesign.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
/root/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/lib/python3.14/importlib/__init__.py:88: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/gui/test_validation_redesign.py:15: in <module>
    from dataloaderpp.ui.grid import DistributionBar
E   ImportError: cannot import name 'DistributionBar' from 'dataloaderpp.ui.grid' (/home/user/dlpp-repo/src/dataloaderpp/ui/grid/__init__.py)
=========================== short test summary info ============================
ERROR tests/unit/test_ui_validation_summary.py
ERROR tests/gui/test_validation_redesign.py
!!!!!!!!!!!!!!!!!!! Interrupted: 2 errors during collection !!!!!!!!!!!!!!!!!!!!
2 errors in 0.20s
```
