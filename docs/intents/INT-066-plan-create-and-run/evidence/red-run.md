# INT-066 red run

The new test files run against commit 44a6bb4 (before any INT-066 code), copied into a clean worktree of it. Every new test fails: the send service, the run lock and the payload journal do not exist, `dlpp plan create` and `dlpp run` are not commands, and the Quick Load page has no runner.

```text
E   ImportError: cannot import name 'SendResult' from 'dataloaderpp.application.jobs'
E   ImportError: cannot import name 'JobRunningError' from 'dataloaderpp.core.journal'
E   ImportError: cannot import name 'JobPayload' from 'dataloaderpp.core.journal'
ERROR tests/unit/test_send_service.py
ERROR tests/unit/test_run_lock.py
ERROR tests/unit/test_job_store.py
3 errors in 0.69s
```

```text
E       AssertionError: {"ok": false, "exit_code": 2, "error": "usage_error", "message": "No such command 'create'."}   (11 times)
E       assert <ExitCode.USAGE: 2> == <ExitCode.VALIDATION_BLOCKED: 10>
E        +  where False = <dataloaderpp.ui.quick_load_view.QuickLoadPresenter object>.has_runner
E       AttributeError: <module 'dataloaderpp.ui.app'> has no attribute 'open_connected_load'
FAILED tests/unit/test_cli_plan_create_and_run.py (12 tests)
FAILED tests/gui/test_app_quick_runner.py::test_quick_load_page_has_a_runner
FAILED tests/gui/test_app_quick_runner.py::test_runner_sends_the_job_to_the_plans_target
14 failed in 3.63s
```

The final checks folded in from the Dec 15 review (re-check of the plan and approval inside the run lock, the artifact's bytes, the payload bound once) are cases in `test_send_service.py` and `test_job_store.py`, so they are in the import errors above.
