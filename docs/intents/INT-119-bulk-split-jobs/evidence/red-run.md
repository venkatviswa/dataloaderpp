# INT-119 red run

Dec 19, 2026. The split and run tests were written first and run against the source as it stood after INT-118, with the new source set aside.

`tests/unit/test_bulk_split.py` with `tests/unit/test_bulk_split_run.py`, before `core/bulk_ingest.py` had `join_uploads`:

```
E   ImportError: cannot import name 'join_uploads' from 'dataloaderpp.core.bulk_ingest'
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
1 error in 0.80s
```

`tests/unit/test_bulk_split_run.py` alone, before the send ran parts:

```
E   dataloaderpp.core.journal.JobNotSendableError: This load needs more than one Bulk job, and one approved plan sends one Bulk job in this release. Split the table, or lower the rows per load.
E   AttributeError: 'JobService' object has no attribute 'parts'
FAILED tests/unit/test_bulk_split_run.py::test_each_part_runs_as_its_own_journaled_job_in_order
FAILED tests/unit/test_bulk_split_run.py::test_the_one_approval_covers_every_part_and_each_part_binds_its_own_upload
FAILED tests/unit/test_bulk_split_run.py::test_the_job_list_shows_the_plans_job_and_not_its_parts
FAILED tests/unit/test_bulk_split_run.py::test_cancel_during_part_1_starts_no_more_parts_and_says_which_ran
FAILED tests/unit/test_bulk_split_run.py::test_a_part_that_never_reaches_salesforce_stops_the_rest
FAILED tests/unit/test_bulk_split_run.py::test_a_part_is_never_sent_on_its_own
FAILED tests/unit/test_bulk_split_run.py::test_parts_open_only_while_the_plans_job_is_approved
FAILED tests/unit/test_bulk_split_run.py::test_a_one_part_load_is_sent_as_one_bulk_job_with_no_parts
8 failed in 2.29s
```

The CLI and Jobs page tests (`test_cli_bulk_parts.py`, `test_ui_jobs_parts.py`, `tests/gui/test_jobs_parts.py`) were written after the engine passed and checked against the new output; the one test INT-038 kept for the old refusal (`test_a_bulk_load_over_one_job_is_refused_before_anything_goes`) was removed, because that load is now sent as parts.
