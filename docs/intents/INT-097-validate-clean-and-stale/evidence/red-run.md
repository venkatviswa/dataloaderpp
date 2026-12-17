# INT-097 red run

The tests ran before the change (Dec 17), in two runs: 7 failed. A clean run still said "No issues yet", a newer saved mapping changed nothing (no banner, hand-off passed the old version on, Load stayed on, Validate showed done), and a plan open on the older version went on to check.

```text
FAILED tests/unit/test_validation_view.py::test_a_clean_run_says_no_issues_were_found
FAILED tests/unit/test_validation_view.py::test_a_newer_mapping_puts_the_checks_out_of_date
FAILED tests/unit/test_step_flow.py::test_out_of_date_checks_keep_load_off - ...
FAILED tests/unit/test_step_flow.py::test_out_of_date_checks_show_validate_as_not_done
FAILED tests/gui/test_validate_clean_and_stale.py::test_a_clean_run_says_so_and_folds_the_detail_away
FAILED tests/gui/test_validate_clean_and_stale.py::test_a_newer_mapping_says_the_checks_are_out_of_date
6 failed, 39 passed in 2.51s
FAILED tests/unit/test_plan_this_load.py::test_a_plan_open_on_an_older_mapping_refuses_to_check
1 failed, 6 deselected in 0.88s
```
