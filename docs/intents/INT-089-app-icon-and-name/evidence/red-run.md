# INT-089 red run

The new tests ran against the code before the change (Dec 16). `tests/gui/test_app_icon.py` could not be collected: the app had no icon or name of its own.

```text
ERROR tests/gui/test_app_icon.py
E   ModuleNotFoundError: No module named 'dataloaderpp.ui.branding'
1 error in 0.09s
```
