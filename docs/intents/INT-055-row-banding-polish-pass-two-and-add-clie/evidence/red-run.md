# INT-055 red run

The new tests run against the base commit 6fbf084 (INT-031's status commit), Dec 15, 2026, before any source change: 42 failed, 74 passed.

```
tests/unit/test_ui_skins.py        16 failed (band and control_border tokens, check-box rules, panel contrast)
tests/unit/test_ui_environments.py  5 failed (add_menu, has_clients, NodeDetails.main)
tests/gui/test_polish_two.py       21 failed (banding, list popup, ticks, Home, Settings, dialog width, + Add, row menu, main button, first client)
```

Each failure is the missing behaviour, for example `AttributeError: 'Tokens' object has no attribute 'band'`, `AttributeError: 'EnvironmentPresenter' object has no attribute 'add_menu'` and `AssertionError: homeAddClient`. Two GUI tests were then adjusted while building: the row-menu test now opens Northwind first (a row inside a closed branch can't be hovered), and nothing else changed.
