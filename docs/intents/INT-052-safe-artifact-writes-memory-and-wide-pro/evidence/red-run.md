# INT-052 red run

Tests written before the code, Dec 14, 2026, at 3dd02c1 plus the new tests, run with `--continue-on-collection-errors`. Three new test files failed to import, because the incremental hash, the staged artifact and the batched profiling did not exist. Every other new case failed because services still read whole files into memory and wrote each artifact and its record in separate commits.

```
E   ImportError: cannot import name 'sha256_file' from 'dataloaderpp.core.models'
E   ImportError: cannot import name 'StagedArtifact' from 'dataloaderpp.core.workspace'
E   ImportError: cannot import name 'SHAPE_BATCH' from 'dataloaderpp.engines.profiling'
ERROR tests/unit/test_artifact_commit.py
ERROR tests/unit/test_artifact_recovery.py
ERROR tests/unit/test_profiling_depth.py
FAILED tests/unit/test_streaming_reads.py::test_engines_read_tables_where_they_are
FAILED tests/unit/test_streaming_reads.py::test_a_failed_import_leaves_nothing
FAILED tests/unit/test_streaming_reads.py::test_a_failed_transform_leaves_nothing
FAILED tests/unit/test_streaming_reads.py::test_a_failed_recipe_run_leaves_nothing
FAILED tests/unit/test_streaming_reads.py::test_an_import_is_one_commit
FAILED tests/unit/test_job_service.py::test_store_result_keeps_file_and_row_in_one_commit
FAILED tests/unit/test_ui_data_view.py::test_a_light_profile_says_so
7 failed, 49 passed, 4 deselected, 3 errors in 12.77s
```

`test_measure_scale.py` was written after this run, with the script change; its cases are in gates.md. After the code, two existing tests were corrected; see intent.md, Departures.
