# INT-062 red run

At 61c0597 (before the change), with the new tests in place. Both files stop at collection: the presenter's status names and the page's tone role and delegate don't exist yet.

```
$ pytest -q tests/unit/test_ui_mapping_status.py tests/gui/test_mapping_redesign.py

==================================== ERRORS ====================================
____________ ERROR collecting tests/unit/test_ui_mapping_status.py _____________
ImportError while importing test module '/home/user/dlpp-repo/tests/unit/test_ui_mapping_status.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
/root/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/lib/python3.14/importlib/__init__.py:88: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/unit/test_ui_mapping_status.py:11: in <module>
    from dataloaderpp.ui.mapping_view import (
E   ImportError: cannot import name 'STATUS_TONES' from 'dataloaderpp.ui.mapping_view' (/home/user/dlpp-repo/src/dataloaderpp/ui/mapping_view.py)
_____________ ERROR collecting tests/gui/test_mapping_redesign.py ______________
ImportError while importing test module '/home/user/dlpp-repo/tests/gui/test_mapping_redesign.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
/root/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/lib/python3.14/importlib/__init__.py:88: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/gui/test_mapping_redesign.py:22: in <module>
    from dataloaderpp.ui.mapping_page import HEADERS, TONE_ROLE, MapDelegate, MappingPage
E   ImportError: cannot import name 'TONE_ROLE' from 'dataloaderpp.ui.mapping_page' (/home/user/dlpp-repo/src/dataloaderpp/ui/mapping_page.py)
=========================== short test summary info ============================
ERROR tests/unit/test_ui_mapping_status.py
ERROR tests/gui/test_mapping_redesign.py
!!!!!!!!!!!!!!!!!!! Interrupted: 2 errors during collection !!!!!!!!!!!!!!!!!!!!
2 errors in 0.24s
```

The link tests came the same afternoon, after Venkat asked for drag and drop. They were run against the presenter and page as they stood at 61c0597, with no Connect view module; both files stop at collection.

```
$ pytest -q tests/unit/test_ui_mapping_links.py tests/gui/test_mapping_connect.py

==================================== ERRORS ====================================
_____________ ERROR collecting tests/unit/test_ui_mapping_links.py _____________
ImportError while importing test module '/home/user/dlpp-repo/tests/unit/test_ui_mapping_links.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
/root/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/lib/python3.14/importlib/__init__.py:88: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/unit/test_ui_mapping_links.py:12: in <module>
    from dataloaderpp.ui.mapping_view import NOT_MAPPED, MapStatus
E   ImportError: cannot import name 'MapStatus' from 'dataloaderpp.ui.mapping_view' (/home/user/dlpp-repo/src/dataloaderpp/ui/mapping_view.py)
______________ ERROR collecting tests/gui/test_mapping_connect.py ______________
ImportError while importing test module '/home/user/dlpp-repo/tests/gui/test_mapping_connect.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
/root/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/lib/python3.14/importlib/__init__.py:88: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/gui/test_mapping_connect.py:15: in <module>
    from dataloaderpp.ui.mapping_canvas import DETAIL_ROLE, REQUIRED_ROLE, Link, _cubic
E   ModuleNotFoundError: No module named 'dataloaderpp.ui.mapping_canvas'
=========================== short test summary info ============================
ERROR tests/unit/test_ui_mapping_links.py
ERROR tests/gui/test_mapping_connect.py
!!!!!!!!!!!!!!!!!!! Interrupted: 2 errors during collection !!!!!!!!!!!!!!!!!!!!
2 errors in 0.18s
```
