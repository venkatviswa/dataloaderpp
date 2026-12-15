# INT-060 red run

At 9450834 (before the change), with the new tests in place:

```
$ pytest -q tests/unit/test_ui_soql_syntax.py tests/gui/test_query_redesign.py
______________ ERROR collecting tests/gui/test_query_redesign.py _______________
ImportError while importing test module '/home/user/dlpp-repo/tests/gui/test_query_redesign.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
/root/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/lib/python3.14/importlib/__init__.py:88: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/gui/test_query_redesign.py:27: in <module>
    from dataloaderpp.ui.query_widgets import SoqlEditor
E   ModuleNotFoundError: No module named 'dataloaderpp.ui.query_widgets'
=========================== short test summary info ============================
ERROR tests/unit/test_ui_soql_syntax.py
ERROR tests/gui/test_query_redesign.py
!!!!!!!!!!!!!!!!!!! Interrupted: 2 errors during collection !!!!!!!!!!!!!!!!!!!!
2 errors in 0.27s
```

Both files fail at collection: `dataloaderpp.ui.query_widgets` and `dataloaderpp.ui.soql_syntax` don't exist yet, and `soql_colors`, `copy_text` and the presenter's `facts` and `safety` are missing. After the change the 12 GUI cases and 13 unit cases pass.
