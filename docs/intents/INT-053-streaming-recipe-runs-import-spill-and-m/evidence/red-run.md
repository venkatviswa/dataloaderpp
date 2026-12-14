# INT-053 red run

Tests written before the code, Dec 14, 2026, at 0434ef9 plus the new tests and the drafted `engines/dedup.py` (not yet called by the engine), run with `--continue-on-collection-errors`. Three new test files failed to import, because the memory guard and the memory reader did not exist. The engine still read each table whole with `read_parquet`, took no DuckDB connection, and the DuckDB connection had no memory cap of its own.

```
E   ModuleNotFoundError: No module named 'dataloaderpp.core.resources'
E   ImportError: cannot import name 'resources' from 'dataloaderpp.core'
E   ImportError: cannot import name 'system_memory' from 'dataloaderpp.infrastructure'
ERROR tests/unit/test_resource_guard.py
ERROR tests/unit/test_resource_guard_services.py
ERROR tests/unit/test_system_memory.py
FAILED tests/unit/test_dedup_spill.py::test_rows_that_only_look_alike_are_never_dropped[None]
FAILED tests/unit/test_dedup_spill.py::test_rows_that_only_look_alike_are_never_dropped[keys1]
FAILED tests/unit/test_dedup_spill.py::test_runs_on_a_caller_connection_with_a_memory_cap
FAILED tests/unit/test_duckdb_store.py::test_the_cap_follows_the_computers_memory
FAILED tests/unit/test_streaming_steps.py::test_copy_rows_keeps_marks_without_reading_the_whole_table
FAILED tests/unit/test_streaming_steps.py::test_the_table_is_never_read_into_memory_whole[cast-block]
FAILED tests/unit/test_streaming_steps.py::test_the_table_is_never_read_into_memory_whole[cast-quarantine]
FAILED tests/unit/test_streaming_steps.py::test_the_table_is_never_read_into_memory_whole[dedupe]
FAILED tests/unit/test_streaming_steps.py::test_the_table_is_never_read_into_memory_whole[filter]
FAILED tests/unit/test_streaming_steps.py::test_the_table_is_never_read_into_memory_whole[split]
FAILED tests/unit/test_streaming_steps.py::test_the_table_is_never_read_into_memory_whole[trim]
11 failed, 454 passed, 3 errors in 11.78s
```

The parity cases (`test_same_results_as_the_eager_engine` in both new files) passed here by design: they compare the engine with a copy of itself (`tests/unit/_eager_transforms.py`), and they are what the new engine has to keep passing. `test_memory_is_capped_and_the_cap_is_locked` also passed, because DuckDB's own default cap (80% of memory) is already a value and the lock already holds; the cap's size is checked by `test_the_cap_follows_the_computers_memory`.
