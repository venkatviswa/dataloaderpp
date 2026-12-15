# INT-023 red run

The new tests run against the base commit f97d777 (INT-025 done), Dec 15, 2026, in a temporary worktree with the main environment's Python. No stubs.

Run 1, over the three new test modules: each fails to import, because `CheckResult`, `ui/connect_view.py` and `ui/connect_dialog.py` don't exist yet:

```
=========================== short test summary info ============================
ERROR tests/unit/test_ui_connect_view.py
ERROR tests/unit/test_signin_rebind.py
ERROR tests/gui/test_connect_dialog.py
!!!!!!!!!!!!!!!!!!! Interrupted: 3 errors during collection !!!!!!!!!!!!!!!!!!!!
3 errors in 0.65s
```

Run 2, over the changed modules: the plan service has no `plans_for_target`, and the Query page still connects on the window's thread, so it never says "Connecting to …":

```
E       AttributeError: 'PlanService' object has no attribute 'plans_for_target'
E       AssertionError: assert 'Production ·...ies run here.' == 'Connecting t...Sales / PROD…'
E         
E         - Connecting to Northwind / Sales / PROD…
E         + Production · read-only · Northwind / Sales / PROD · org 00DDn0000000SrcMAE. Only SELECT queries run here.
FAILED tests/unit/test_plan_service.py::test_plans_for_target_lists_every_plan_that_writes_to_it
FAILED tests/gui/test_query_page.py::test_the_window_shows_the_query_page_for_the_selected_environment
2 failed, 29 passed in 3.17s
```

The other existing tests in those two files still pass at the base, so the changes to them only add waits for the page's worker.
