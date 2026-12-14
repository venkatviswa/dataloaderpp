# INT-012 red run

Tests were written before any code (commit fc53ddb holds the intent only). Run on Dec 14, 2026, `QT_QPA_PLATFORM=offscreen`. The new modules did not exist, so their five test files stop at collection; the theme values did not exist, so the preferences test fails on validation (the two older values pass, as they should).

```text
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/gui/test_app.py:11: in <module>
    from dataloaderpp.ui import app
E   ImportError: cannot import name 'app' from 'dataloaderpp.ui' (src/dataloaderpp/ui/__init__.py)
=========================== short test summary info ============================
ERROR tests/unit/test_ui_skins.py
ERROR tests/unit/test_ui_presenter.py
ERROR tests/gui/test_shell.py
ERROR tests/gui/test_shell_accessibility.py
ERROR tests/gui/test_app.py
!!!!!!!!!!!!!!!!!!! Interrupted: 5 errors during collection !!!!!!!!!!!!!!!!!!!!
5 errors in 0.17s
----
E           dataloaderpp.core.errors.ContractError: Preferences failed validation: 1 problem(s) at appearance.theme.
E           dataloaderpp.core.errors.ContractError: Preferences failed validation: 1 problem(s) at appearance.theme.
E           dataloaderpp.core.errors.ContractError: Preferences failed validation: 1 problem(s) at appearance.theme.
E           dataloaderpp.core.preferences.InvalidSettingError: The value of appearance.theme is not accepted (the value is not shown).
E               dataloaderpp.core.preferences.InvalidSettingError: The value of DLPP_APPEARANCE_THEME is not accepted (the value is not shown).
FAILED tests/unit/test_core_preferences_skins.py::test_each_skin_is_a_theme[standard]
FAILED tests/unit/test_core_preferences_skins.py::test_each_skin_is_a_theme[high_contrast]
FAILED tests/unit/test_core_preferences_skins.py::test_each_skin_is_a_theme[glass]
FAILED tests/unit/test_core_preferences_skins.py::test_skin_round_trips_through_with_setting
FAILED tests/unit/test_core_preferences_skins.py::test_environment_variable_can_pick_a_skin
5 failed, 4 passed in 2.31s
```

One test was added after the code: `test_open_with_nothing_selected_says_so` (tests/gui/test_shell.py), when the Open button changed from disabled-until-selected to always enabled so Tab can reach it. It is not counted as test-first.
