# INT-120 red run

Dec 19, 2026. `tests/unit/test_cli_bulk_errors.py` was written first and run against the source as it stood after INT-119, when `dlpp job errors` and `dlpp job retry` refused every Bulk job.

```
E       assert <ExitCode.REFUSED: 3> == 0
E       AssertionError: ('{"ok": false, "exit_code": 3, "error": "connection_needed", "message": "Errors and retry for a Bulk job need its upload rebuilt from the connected schema, which comes with connecting to the org; nothing was changed."}
FAILED tests/unit/test_cli_bulk_errors.py::test_job_errors_groups_a_bulk_jobs_failed_rows
FAILED tests/unit/test_cli_bulk_errors.py::test_job_retry_makes_a_table_of_a_bulk_jobs_failed_rows_and_sends_nothing
FAILED tests/unit/test_cli_bulk_errors.py::test_errors_and_retry_cover_every_part_of_a_split_load
FAILED tests/unit/test_cli_bulk_errors.py::test_a_part_points_to_the_plans_job
FAILED tests/unit/test_cli_bulk_errors.py::test_a_bulk_job_with_no_stored_results_says_so_and_changes_nothing
FAILED tests/unit/test_cli_bulk_errors.py::test_a_bulk_job_with_no_saved_schema_says_how_to_get_one
6 failed in 7.06s
```

Two tests were then corrected to read the error message where the CLI writes it (`message` at the top of the JSON error, not under `error`), and the old guard in `tests/unit/test_cli_jobs.py` (`test_a_bulk_job_needs_a_connection`) became `test_a_bulk_job_needs_the_schema_saved_for_its_target`, because the refusal it checked is gone.
