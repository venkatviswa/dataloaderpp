# INT-061 red run

At fd9ecb3 (before the change), with the new tests in place. The unit file stops at collection because the step functions are missing; the GUI file collects (it opens the existing dialog) and every case fails on a missing part.

```
$ pytest -q tests/unit/test_ui_connect_steps.py tests/gui/test_connect_redesign.py
==================================== ERRORS ====================================
_____________ ERROR collecting tests/unit/test_ui_connect_steps.py _____________
ImportError while importing test module '/home/user/dlpp-repo/tests/unit/test_ui_connect_steps.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
/root/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/lib/python3.14/importlib/__init__.py:88: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/unit/test_ui_connect_steps.py:4: in <module>
    from dataloaderpp.ui.connect_view import (
E   ImportError: cannot import name 'StepState' from 'dataloaderpp.ui.connect_view' (/home/user/dlpp-repo/src/dataloaderpp/ui/connect_view.py)
=========================== short test summary info ============================
ERROR tests/unit/test_ui_connect_steps.py

$ pytest -q tests/gui/test_connect_redesign.py
FAILED tests/gui/test_connect_redesign.py::test_the_header_has_the_mark_title_and_declared_line
FAILED tests/gui/test_connect_redesign.py::test_only_the_picked_card_shows_its_fields
FAILED tests/gui/test_connect_redesign.py::test_clicking_anywhere_on_a_card_picks_it
FAILED tests/gui/test_connect_redesign.py::test_the_certificate_card_is_greyed_with_a_v1_chip
FAILED tests/gui/test_connect_redesign.py::test_verifying_hides_the_choices_and_marks_the_steps
FAILED tests/gui/test_connect_redesign.py::test_the_org_question_comes_after_the_sign_in_step
FAILED tests/gui/test_connect_redesign.py::test_a_failure_shows_where_it_stopped_with_details_to_open
FAILED tests/gui/test_connect_redesign.py::test_browser_details_never_show_the_consumer_key
FAILED tests/gui/test_connect_redesign.py::test_icons_are_drawn_in_the_window_skin
FAILED tests/gui/test_connect_redesign.py::test_the_rebind_dialog_has_a_warning_card_and_a_plans_card
10 failed in 2.72s
```
