# INT-108 red run

Run on Dec 17, 2026 before the change, with the new and changed tests in place.

```text
ImportError while importing test module '/home/user/dlpp-repo/tests/gui/test_step_tips.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
/root/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/lib/python3.14/importlib/__init__.py:88: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/gui/test_step_tips.py:14: in <module>
    from dataloaderpp.ui.home_view import STEPS, Step, step_need, step_needs_org, step_tip
E   ImportError: cannot import name 'step_needs_org' from 'dataloaderpp.ui.home_view' (/home/user/dlpp-repo/src/dataloaderpp/ui/home_view.py)
_____________ ERROR collecting tests/unit/test_ui_connect_view.py ______________
ImportError while importing test module '/home/user/dlpp-repo/tests/unit/test_ui_connect_view.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
/root/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/lib/python3.14/importlib/__init__.py:88: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/unit/test_ui_connect_view.py:44: in <module>
    from dataloaderpp.ui.environments import (
E   ImportError: cannot import name 'CONNECT_HINT' from 'dataloaderpp.ui.environments' (/home/user/dlpp-repo/src/dataloaderpp/ui/environments.py)
=========================== short test summary info ============================
ERROR tests/gui/test_map_connect_card.py
ERROR tests/gui/test_step_tips.py
ERROR tests/unit/test_ui_connect_view.py
!!!!!!!!!!!!!!!!!!! Interrupted: 3 errors during collection !!!!!!!!!!!!!!!!!!!!
3 errors in 0.47s
E       AssertionError: assert 'Test passed:...heck matches.' == 'Connected: e...heck matches.'
E         + Test passed: every check matches.
FAILED tests/unit/test_mapping_view.py::test_map_needs_an_org_until_the_environment_is_bound
FAILED tests/unit/test_mapping_view.py::test_picking_the_same_environment_again_reads_a_new_binding
FAILED tests/gui/test_environment_dock.py::test_menu_shows_leaf_actions_only_on_environments
FAILED tests/gui/test_connect_dialog.py::test_test_connection_fills_the_last_verification
4 failed, 53 passed in 6.56s
```
