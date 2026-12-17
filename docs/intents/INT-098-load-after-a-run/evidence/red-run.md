# INT-098 red run

The tests ran before the change (Dec 17): 4 failed and one file could not import. The plan panel had no warning list and no working chip, Job history did not open the new job, and neither the presenter nor the runner named a failed run's top error.

```text
E   ImportError: cannot import name 'failure_line' from 'dataloaderpp.ui.quick_load_view' (src/dataloaderpp/ui/quick_load_view.py)
ERROR tests/unit/test_failure_line.py
1 error in 0.63s
FAILED tests/gui/test_app_quick_runner.py::test_a_failed_run_names_its_top_error
1 failed, 4 passed in 4.70s
FAILED tests/gui/test_load_after_a_run.py::test_each_warning_is_listed_under_the_chips
FAILED tests/gui/test_load_after_a_run.py::test_a_clean_plan_shows_no_warning_list
FAILED tests/gui/test_load_after_a_run.py::test_after_a_run_job_history_opens_the_new_job
3 failed in 5.83s
```
