# INT-059 red run

At 8989561 (before the change), with the new tests in place:

```
$ pytest -q tests/unit/test_ui_prepare_cards.py tests/gui/test_prepare_redesign.py
==================================== ERRORS ====================================
_____________ ERROR collecting tests/unit/test_ui_prepare_cards.py _____________
ImportError while importing test module '/home/user/dlpp-repo/tests/unit/test_ui_prepare_cards.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
/root/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/lib/python3.14/importlib/__init__.py:88: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/unit/test_ui_prepare_cards.py:12: in <module>
    from dataloaderpp.ui.skins import (
E   ImportError: cannot import name 'changed_cell_color' from 'dataloaderpp.ui.skins' (/home/user/dlpp-repo/src/dataloaderpp/ui/skins.py)
_____________ ERROR collecting tests/gui/test_prepare_redesign.py ______________
ImportError while importing test module '/home/user/dlpp-repo/tests/gui/test_prepare_redesign.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
/root/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/lib/python3.14/importlib/__init__.py:88: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/gui/test_prepare_redesign.py:29: in <module>
    from dataloaderpp.ui.prepare_widgets import StepCardDelegate
E   ModuleNotFoundError: No module named 'dataloaderpp.ui.prepare_widgets'
=========================== short test summary info ============================
ERROR tests/unit/test_ui_prepare_cards.py
ERROR tests/gui/test_prepare_redesign.py
!!!!!!!!!!!!!!!!!!! Interrupted: 2 errors during collection !!!!!!!!!!!!!!!!!!!!
2 errors in 0.28s
```
