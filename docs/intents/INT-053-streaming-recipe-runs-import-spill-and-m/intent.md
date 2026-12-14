# INT-053: Streaming recipe runs, import spill and memory guard

- **Release:** 0.2.0 (offline studio)
- **SPEC IDs:** PREP-01 to PREP-06, EXP-01, STO-07, §14 (dataset scale, reliability)
- **ADRs touched:** none
- **Size:** two days part-time, one commit for the code, one for the docs
- **Status:** done
- **Mockup:** none

## Why

Venkat, Dec 14 ("Add INT-053 to MVP", after "Use lazyframes may be ?"): a recipe run or an import on a big file should finish, or stop with a clear message, instead of the system killing the app. INT-052 measured the limits on a 15.7 GB machine: the 5M x 50 and 1M x 300 recipe runs were killed at 13.6 GB, and the 1M x 300 import peaked at 11 GB.

## What the code does today (checked Dec 14 at 0434ef9)

- **Steps.** `engines/transforms.apply_operation` reads the whole input table with `pl.read_parquet`, applies one operation eagerly, and writes the result. `engines/recipes.apply_recipe` calls it once per step, so each step holds its input and output in memory at the same time. Cells changed are counted by joining the input and output frames.
- **Exact duplicates.** `_deduplicated` ranks every row with window expressions (`over(keys)`) on the whole frame, plus a struct rank across all data columns. `conflict_groups` (Prepare screen) does the same on the whole table.
- **Import.** `engines/csv_import.parse_csv` reads the CSV with DuckDB into a temporary table, then copies it to Parquet. The workspace DuckDB sets `temp_directory` to `tmp/` but no `memory_limit`, so DuckDB may use about 80% of memory before it spills.
- **Guard.** Nothing checks memory or disk before a run.

## Scope

- `src/dataloaderpp/engines/transforms.py`: every operation except exact duplicates runs as a Polars lazy plan: `scan_parquet`, the operation's expressions, `sink_parquet` with the streaming engine. One streaming pass first gathers the step's counts (rows in, failing rows and the first ten failing row numbers, rows kept, cells changed); a quarantine step sinks its failing rows to the quarantine file in a second pass. Payload marks are written with `sink_parquet(metadata=...)` as now.
- `src/dataloaderpp/engines/dedup.py` (new): exact duplicates decided in DuckDB, which spills to `tmp/`. DuckDB returns only row numbers and the quarantine columns (failed column, reason, group); Polars then sinks the kept rows and the quarantine rows from the input with streaming semi and inner joins that keep file order, so column types and marks stay as they are.
- `src/dataloaderpp/engines/recipes.py`: passes the workspace DuckDB connection to the duplicate step; the dry-run sample and preview paths stay on the first rows as now.
- `src/dataloaderpp/application/recipes/service.py`, `application/transforms/service.py`: hand the open workspace connection to the engine.
- `src/dataloaderpp/infrastructure/workspace/duckdb_store.py`: sets `memory_limit` before the configuration is locked, so the import's temporary table and the duplicate step spill to `tmp/` instead of filling memory.
- `src/dataloaderpp/core/resources.py` (new) and `src/dataloaderpp/infrastructure/system_memory.py` (new): the guard. Before an import or a recipe run, the service compares an estimate of the run's needs with the memory available and the free space on the workspace disk, and refuses with `ResourceLowError` (code `resource_low`, exit code refused) that says how much it needs and how much is free, never a file name or value. Available memory is read with the standard library only (`/proc/meminfo` on Linux, `sysctl` and `vm_stat` on macOS, `GlobalMemoryStatusEx` on Windows); when it can't be read, the guard checks disk only and says nothing.
- `src/dataloaderpp/application/imports/service.py`: the guard before an import.
- `scripts/measure_scale.py`: unchanged recipe, so the numbers compare with INT-052; the CSV is now built in a child process (see Departures).
- `src/dataloaderpp/engines/row_groups.py` (new), and the CSV, Parquet and Excel imports: tables are written in row groups sized by their width (see Departures).

## Out of scope

- A different CSV parser. Polars `scan_csv` can't tell a quoted empty field from an unquoted one, which INT-009 keeps apart, and has no rejects table; the import stays on DuckDB and gets a memory limit instead.
- Fusing all steps of a recipe into one plan: each step's counts and quarantine file are part of its result, so each step stays one lazy plan of its own (input file, output file). Disk passes rise; memory stays flat.
- Previews (first 1,000 rows) and the recipe dry run (first 1,000 rows): already small, unchanged.
- Profiling: INT-052 already batched it; the memory limit applies to it too.
- Windows and macOS measurements: owed with the CI run.

## Constraints

- No new library: Polars streaming, DuckDB settings and the standard library only.
- Every step's result (rows in, out, quarantined, skipped, filtered, deduplicated, cells changed), the quarantine files and their columns, the first ten row numbers in a blocked error, payload marks, column types and the one-commit artifact writes stay exactly as now; the existing transform, recipe and duplicate tests are the check.
- Benchmarks are local measurements at 100K x 30, 1M x 30, 5M x 50 and 1M x 300, before and after, never CI gates.
- Synthetic data only; logs and errors keep counts and sizes, never values or file names.
- Tests that must not change: all existing tests. Assertions that may change, and why: none planned; a test that counts files in a recipe's work folder may see a quarantine pass's file only while the step runs.

## Decisions made before starting

- Venkat, Dec 14: LazyFrames with the streaming engine for recipe steps; quarantine as a second output (an extra pass is fine); duplicates in DuckDB with spill; import peak brought down; a memory guard that refuses with a clear message; a DuckDB memory limit and spill folder. Previews, quarantine and one-commit writes behave as now. Benchmarks before and after at the INT-052 sizes.
- The import keeps DuckDB's parser for the reason under Out of scope; its peak comes down through the memory limit.
- DuckDB `memory_limit`: 40% of physical memory, at least 1 GiB, set per workspace connection.
- Guard numbers are picked from the after-benchmarks and written here before closing.

## Open questions

- [x] Guard thresholds: set from the after-benchmarks (evidence/benchmarks.md): memory, 2 GiB free for a recipe run and the DuckDB cap (or seven times the file, if smaller) plus 1 GiB for an import; disk, three times the file for an import (five for cp1252) and four times the table for a recipe run.

## Files that change

- src/dataloaderpp/engines/transforms.py
- src/dataloaderpp/engines/dedup.py
- src/dataloaderpp/engines/row_groups.py
- src/dataloaderpp/engines/recipes.py
- src/dataloaderpp/engines/csv_import.py
- src/dataloaderpp/engines/parquet_import.py
- src/dataloaderpp/engines/xlsx_import.py
- src/dataloaderpp/application/recipes/service.py
- src/dataloaderpp/application/transforms/service.py
- src/dataloaderpp/application/imports/service.py
- src/dataloaderpp/infrastructure/workspace/duckdb_store.py
- src/dataloaderpp/infrastructure/system_memory.py
- src/dataloaderpp/core/resources.py
- src/dataloaderpp/core/transforms.py
- src/dataloaderpp/cli/exit_codes.py
- src/dataloaderpp/bootstrap.py
- tests/unit/_eager_transforms.py
- tests/unit/_parity.py
- tests/unit/test_streaming_steps.py
- tests/unit/test_dedup_spill.py
- tests/unit/test_row_groups.py
- tests/unit/test_resource_guard.py
- tests/unit/test_resource_guard_services.py
- tests/unit/test_system_memory.py
- tests/unit/test_duckdb_store.py
- scripts/measure_scale.py

## Departures

- `conflict_groups` (Prepare screen) stays in Polars: it reads the first-rows sample the screen shows, not the whole table, so it never meets a big table.
- Tests: the planned `test_dedup_engine.py` and `test_workspace_duckdb.py` became `test_dedup_spill.py` and new cases in the existing `test_duckdb_store.py`. The slow peak-memory test was replaced by a test that makes `pl.read_parquet` and `DataFrame.write_parquet` fail during every operation, plus the benchmarks; a peak bound in a unit test was too machine-dependent.
- Duplicates compare rows by a hash of their values, then check every pair the hash calls copies value by value before anything is dropped; a mismatch stops the step with the new `transform_duplicate_check` error. Carrying whole row values through DuckDB's window operators ran out of memory at 5M x 50.
- `table_before` and `preview_step` (Prepare previews) keep their own short connection: they work on the first rows only.
- The transform service (one step from the Prepare screen) has no guard: it works on samples.
- Row group size (`engines/row_groups.py`), found by the 1M x 300 run: Polars and DuckDB wrote 122,880-row groups whatever the width, and both read a group as one piece, so every streaming pass over a 300-column table peaked near 4 GB. Tables are now written in groups of about two million cells (whole 2,048-row vectors, 2,048 to 122,880 rows). The duplicate step's "which column differs" query moved from `count(DISTINCT ...)`, which can't spill, to `min`/`max`; its filled-cell count is a balanced sum, so a table of 1,000 columns stays under DuckDB's expression depth limit.
- `scripts/measure_scale.py` builds its CSV in a child process. On Linux a child process starts with its parent's peak memory, so every stage's peak had a floor of the CSV build's peak (1.7 GB at 1M x 30). INT-052's profile and export peaks were floors, not readings; that explains the "10 GB CLI profile" note in BACKLOG. Before and after were both measured again with the fixed script.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_streaming_steps.py | each operation runs without `pl.read_parquet` of the whole input; results equal the eager reference on a generated table | `read_parquet` is called |
| tests/unit/test_streaming_steps.py | a step's peak memory stays under a bound on a table larger than the bound (slow marker) | peak grows with the table |
| tests/unit/test_dedup_engine.py | DuckDB duplicates equal the Polars reference for every survivor rule, keys, nulls, picks and conflicts; types and marks kept | module missing |
| tests/unit/test_resource_guard.py | an import or recipe run whose estimate exceeds free memory or disk is refused with `resource_low`, nothing stored | no guard |
| tests/unit/test_system_memory.py | available memory parsed from sample `/proc/meminfo` and `vm_stat` text; unreadable gives none | module missing |
| tests/unit/test_workspace_duckdb.py | the workspace connection has a memory limit and it can't be changed | no limit |

## Done when

- [x] 5M x 50 and 1M x 300 recipe runs finish on the 15.7 GB machine, with peaks recorded before and after
- [x] 1M x 300 import peak recorded before and after
- [x] Every existing transform, recipe, duplicate and preview test passes unchanged
- [x] A run that won't fit is refused with `resource_low` before it starts
- [x] Full gate green (`bash scripts/check.sh`), except the dependency audit, which needs CI
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger, BUILD_PLAN, BACKLOG and CHANGELOG Unreleased updated in the same commit
