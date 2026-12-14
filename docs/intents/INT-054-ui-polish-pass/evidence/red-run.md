# INT-054 red run

Tests written before the code, Dec 14, 2026, at 6dc9d46 plus the new tests. No stubs: `ui/components.py` and the `ui/icons` package did not exist and `skins` had no scales.

Run: `QT_QPA_PLATFORM=offscreen uv run pytest tests/unit/test_ui_skins.py tests/gui/test_ui_components.py tests/gui/test_ui_polish.py`. Result: 3 errors during collection. `tests/gui/test_ui_icons.py` was written after this run, when the icon module became a package (a module named `icons` clashed with the asset folder), so it has no red run of its own.

```
E   ImportError: cannot import name 'SPACING' from 'dataloaderpp.ui.skins' (/home/user/dlpp-repo/src/dataloaderpp/ui/skins.py)
E   ImportError: cannot import name 'components' from 'dataloaderpp.ui' (/home/user/dlpp-repo/src/dataloaderpp/ui/__init__.py)
E   ImportError: cannot import name 'components' from 'dataloaderpp.ui' (/home/user/dlpp-repo/src/dataloaderpp/ui/__init__.py)
ERROR tests/unit/test_ui_skins.py
ERROR tests/gui/test_ui_components.py
ERROR tests/gui/test_ui_polish.py
3 errors in 0.21s
```
