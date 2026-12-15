# INT-044 part 2: red run

The two new test files run on the working tree with `ui/quick_load_view.py` and `ui/quick_load_page.py` moved aside, before the page existed. Both fail to import: the modules do not exist yet.

```text
______________ ERROR collecting tests/gui/test_quick_load_page.py ______________
ImportError while importing test module 'tests/gui/test_quick_load_page.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
/root/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/lib/python3.14/importlib/__init__.py:88: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/gui/test_quick_load_page.py:29: in <module>
    from dataloaderpp.ui.quick_load_page import QuickLoadPage
E   ModuleNotFoundError: No module named 'dataloaderpp.ui.quick_load_page'
=========================== short test summary info ============================
ERROR tests/unit/test_ui_quick_load_view.py
ERROR tests/gui/test_quick_load_page.py
!!!!!!!!!!!!!!!!!!! Interrupted: 2 errors during collection !!!!!!!!!!!!!!!!!!!!
2 errors in 0.15s
```
