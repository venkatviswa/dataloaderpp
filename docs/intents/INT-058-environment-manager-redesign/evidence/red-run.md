# INT-058 red run

At 885de89 (before the change), with the new and changed tests in place:

```
$ pytest -q tests/unit/test_ui_environments_view.py tests/unit/test_ui_connect_view.py tests/gui/test_environments_page.py
E   ImportError: cannot import name 'Chip' from 'dataloaderpp.ui.environments' (/home/user/dlpp-repo/src/dataloaderpp/ui/environments.py)
ERROR tests/unit/test_ui_environments_view.py
ERROR tests/gui/test_environments_page.py
ERROR tests/unit/test_ui_connect_view.py
!!!!!!!!!!!!!!!!!!! Interrupted: 3 errors during collection !!!!!!!!!!!!!!!!!!!!
3 errors in 0.23s
```

The header test, written before the fix to the breadcrumb, with the rest of the change in place:

```
$ pytest -q tests/gui/test_connect_dialog.py::test_the_header_says_connected_for_a_verified_environment
E       assert False
E        +  where False = <built-in method endswith of str object at 0x7fde6f6efd70>('UAT · Connected')
E        +    where <built-in method endswith of str object at 0x7fde6f6efd70> = 'Acme Synthetic / Acme Core / UAT · Not connected'.endswith
E        +      where 'Acme Synthetic / Acme Core / UAT · Not connected' = <built-in method text of PySide6.QtWidgets.QLabel object at 0x7fde6f5048c0>()
E        +        where <built-in method text of PySide6.QtWidgets.QLabel object at 0x7fde6f5048c0> = <PySide6.QtWidgets.QLabel(0x30693430, name="breadcrumb") at 0x7fde6f5048c0>.text
```
