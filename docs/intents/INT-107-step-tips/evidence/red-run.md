# INT-107 red run

`PYTHONPATH=. QT_QPA_PLATFORM=offscreen uv run --frozen pytest -q -p no:randomly tests/gui/test_step_tips.py`, before the change:

```
E   ImportError: cannot import name 'step_need' from 'dataloaderpp.ui.home_view' (/home/user/dlpp-repo/src/dataloaderpp/ui/home_view.py)
=========================== short test summary info ============================
ERROR tests/gui/test_step_tips.py
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
1 error in 0.10s
```
