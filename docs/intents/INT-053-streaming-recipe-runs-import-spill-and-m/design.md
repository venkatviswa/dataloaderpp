# INT-053 design

## Problem

A recipe step read its whole input table, built its whole output and wrote it, so a step held two copies of the table at once; the exact-duplicates step added window ranks over the whole frame. At 5M x 50 and 1M x 300 the recipe run was killed at 13.6 GB on a 15.7 GB machine. The workspace DuckDB had no memory limit, so an import could take about 80% of memory before it spilled. Nothing checked whether a run would fit.

## Options considered

| Option | For | Against |
|---|---|---|
| One lazy plan for the whole recipe | One read, one write | Each step's counts, quarantine file and blocked error are part of its result; a fused plan can't give them without re-running the plan per step |
| One lazy plan per step, streaming sink (chosen) | Memory stays flat; results unchanged | One or two extra reads of the input per step (counts, quarantine) |
| Duplicates in Polars streaming | One engine | Polars `over()` windows and group ranks are not streaming; they collect the frame |
| Duplicates in DuckDB with spill (chosen) | Window and group work spills to `tmp/` | Two engines must agree; covered by parity tests against the old engine |
| Polars `scan_csv` for imports | Streaming parse | Can't tell a quoted empty field from an unquoted one; no rejects table (INT-009) |

## Chosen approach

- **Steps.** `apply_operation` scans the input with `scan_parquet(glob=False)` and builds a `_Plan` (column order, new values, renames, a keep filter, which columns count as changed). One streaming `select` gathers the counts; then `with_columns`, `filter`, `rename` and `select` run into `sink_parquet(engine="streaming")` with the payload marks as metadata. Conversion steps add the failing flag and reason first; a block step reads only the first ten failing row numbers, a quarantine step sinks the failing rows in a second pass.
- **Exact duplicates** (`engines/dedup.py`). DuckDB reads the input Parquet and builds a narrow table (row number, keys, order columns, a hash of the data columns, a count of filled cells), then one row per key group (conflict, pick present) and one decision row per input row (survivor, first in group, same version as survivor). Survivor rules, picks, nulls and conflicts follow the old engine exactly. Rows the hash calls copies are compared value by value before anything is dropped; a mismatch stops the step (`transform_duplicate_check`). DuckDB writes only the row numbers to drop and the quarantine rows' labels; Polars streams the kept rows and the quarantine rows out of the input with anti and inner joins that keep file order, so types and marks are untouched.
- **Memory limit.** The workspace connection sets `memory_limit` to 40% of physical memory (at least 1 GiB; 2 GiB when it can't be read) before the configuration is locked. Imports run in DuckDB on that connection, so they spill to `tmp/`.
- **Row groups.** Imports and steps write Parquet row groups of about two million cells (`engines/row_groups.py`), because both engines read a group as one piece; with the default 122,880-row groups a streaming pass over a 300-column table held about 4 GB.
- **Guard.** Before an import or a full recipe run, the service asks a `ResourceProbe` for available memory and free disk on the workspace drive and compares them with an estimate from the input size; a run that won't fit stops with `resource_low` before anything is written. An unreadable number skips that check.

## Interfaces

- `engines.transforms.apply_operation(source, target, quarantine, operation, *, con: duckdb.DuckDBPyConnection | None = None) -> TransformResult`
- `engines.dedup.deduplicate(source, target, quarantine, operation, metadata, *, con=None) -> DedupCounts`
- `engines.recipes.apply_recipe(..., rows=None, con=None)`
- `engines.row_groups.row_group_rows(columns) -> int`
- `core.resources`: `ResourceProbe` (protocol: `physical_memory`, `available_memory`, `free_disk`), `Needs`, `import_needs(source_bytes, *, transcoded, physical)`, `physical(probe)`, `recipe_needs(table_bytes)`, `check`, `guard`, `duckdb_memory_limit(physical)`, `ResourceLowError` (code `resource_low`, exit code refused)
- `core.transforms.TransformDuplicateCheckError` (code `transform_duplicate_check`, exit code internal)
- `infrastructure.system_memory.OsResourceProbe` (standard library only)
- `duckdb_store.connect(..., physical_memory: int | None = None)`
- `ImportService(..., resources=)`, `RecipeService(..., resources=)`

## Risks and how the tests cover them

- **New engine gives other results.** The old engine is kept as a test reference (`tests/unit/_eager_transforms.py`); `test_streaming_steps.py` (44 cases x 6 seeds) and `test_dedup_spill.py` (14 cases x 12 seeds) compare results, tables, types, marks, quarantine files and errors with it on random tables with nulls, ties and conflicts.
- **A step reads the whole table.** A test makes `pl.read_parquet` and `DataFrame.write_parquet` raise and runs every operation.
- **Hash collision drops a different row.** A test forces every hash to collide and expects `transform_duplicate_check` and no output.
- **Duplicates still run out of memory.** A 400K x 12 table is deduplicated on a connection capped at 100 MB; the benchmarks run 5M x 50 and 1M x 300, and a 1M x 300 run where every row conflicts.
- **Wide tables.** `test_row_groups.py` checks group sizes after imports and steps on a 1,000-column table, which also covers DuckDB's expression depth limit.
- **Helper files left behind.** Tests check the work folder after success, a block and an error.
- **Guard refuses a run that would fit, or misses one that won't.** Factors set from the benchmarks (evidence/benchmarks.md); services tested with a fake probe, including unknown numbers.
