# INT-065 red run

At 47dbdb2 (before the change), with the new tests in place. The presenter test stops at collection (`DecisionView` doesn't exist yet) and the page tests fail on missing widgets.

```

==================================== ERRORS ====================================
___________ ERROR collecting tests/unit/test_ui_advisor_decision.py ____________
ImportError while importing test module '/home/user/dlpp-repo/tests/unit/test_ui_advisor_decision.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
/root/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/lib/python3.14/importlib/__init__.py:88: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/unit/test_ui_advisor_decision.py:11: in <module>
    from dataloaderpp.ui.advisor_view import AdvisorPresenter, DecisionView
E   ImportError: cannot import name 'DecisionView' from 'dataloaderpp.ui.advisor_view' (/home/user/dlpp-repo/src/dataloaderpp/ui/advisor_view.py)
=========================== short test summary info ============================
ERROR tests/unit/test_ui_advisor_decision.py
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
1 error in 0.53s
----------------------------- Captured Qt messages -----------------------------
QtWarningMsg: This plugin does not support propagateSizeHints() (IGNORED)
=========================== short test summary info ============================
FAILED tests/gui/test_advisor_redesign.py::test_the_title_row_holds_the_mark_and_the_one_primary
FAILED tests/gui/test_advisor_redesign.py::test_before_advice_the_empty_state_shows_and_the_cards_hide
FAILED tests/gui/test_advisor_redesign.py::test_the_decision_summary_fills_after_advice
FAILED tests/gui/test_advisor_redesign.py::test_the_cards_open_close_and_show_rule_ids
FAILED tests/gui/test_advisor_redesign.py::test_the_api_card_has_one_row_per_object
FAILED tests/gui/test_advisor_redesign.py::test_not_checked_sits_inside_risks
FAILED tests/gui/test_advisor_redesign.py::test_the_full_table_is_closed_by_default
FAILED tests/gui/test_advisor_redesign.py::test_an_edit_hides_the_cards_again
FAILED tests/gui/test_advisor_redesign.py::test_the_page_repaints_in_a_new_skin
FAILED tests/gui/test_advisor_redesign.py::test_the_window_gives_the_page_its_skin_and_the_context_steps_aside
10 failed in 9.25s
```
