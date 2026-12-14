# INT-052: Safe artifact writes, memory and wide profiling

- **Release:** 0.2.0 (offline studio)
- **SPEC IDs:** STO-06, STO-07, EXP-03, EXP-05, §14 (dataset scale, reliability)
- **ADRs touched:** none
- **Size:** two days part-time, one commit for the code, one for the docs
- **Status:** in progress
- **Mockup:** none (one label on the Data page's profile pane)

## Why

From the outside code review Venkat approved on Dec 14 ("Go with that"): no new features, but the offline studio should not leave half-written results after a crash, should not hold a table in memory several times over, and should profile wide tables in reasonable time. Each point was checked against the code first (below); none was already handled in full.

## What the code does today (checked Dec 14 at 3dd02c1)

- **Writes.** `put_artifact` writes each file straight to its final name in `artifacts/`. An import (source, table, import record), a transform or recipe run (table, quarantines, run record) and a job result (file, job result row) are written in separate steps, so a crash between them leaves a table with no run record, or a source with no table. Startup recovery only empties `tmp/`; a file left in `artifacts/` by a crash is never removed.
- **Memory.** Services read every artifact into memory as bytes, hash it in memory, write it to `tmp/` again, run the engine, then read the result back into memory as bytes to store it. Baseline at 1M rows by 30 columns (331 MB CSV, Linux, 4 CPUs): import 2.2 GB peak, profile 1.8 GB, recipe 2.2 GB, export 1.8 GB.
- **Profiling.** Row, null and blank counts are already one query for all columns (kept). Everything else is one to four queries per column, each reading the table again when the profile is exact: about 900 queries for 300 columns. There is no lighter depth for wide tables.
- **Benchmarks.** `scripts/measure_profile.py` measures profiling only, at one size.

## Scope

- `src/dataloaderpp/core/workspace.py`: `StagedArtifact` (an `Artifact` and the path of its file in the workspace `tmp/`); the store port gains `commit(folder, staged, records)` and `artifact_path(folder, artifact_id)`.
- `src/dataloaderpp/infrastructure/workspace/store.py`:
  - `commit`: checksums each staged file as a stream (`hashlib.file_digest`) before taking the lock; then, in one `BEGIN IMMEDIATE` transaction, inserts every artifact row and every record (import, transform, recipe run, job result), moves each file from `tmp/` to `artifacts/<id>` (never over a live artifact), makes it read-only, syncs the folder and commits. Any failure before the commit puts nothing in place: moved files are removed and the transaction rolls back.
  - `put_artifact(bytes)` stays, staging its bytes in `tmp/` and calling `commit`.
  - `artifact_path`: checks the file's checksum as a stream and returns its read-only path, so engines read it where it is, with no copy.
  - `recover`: also removes files in `artifacts/` that have no live row, under the same write lock as `commit`, so it never removes a file another process is committing. Returns the count, which the open log line already carries.
- `src/dataloaderpp/application/workspaces/service.py`: `add_artifacts(workspace_id, staged, records)` and `artifact_path(...)`.
- Writers move to one commit each: `application/imports/service.py` (CSV, CSV in chunks, Excel, Parquet), `application/transforms/service.py`, `application/recipes/service.py`, `application/profiling/service.py`, `application/jobs/service.py` (result file and its job result row, in line with the INT-036 journal), `application/jobs/reconcile.py` (retry table).
- Readers use the checked path instead of bytes and a copy: `application/exports/service.py`, `application/diffs/service.py`, `application/preview/service.py`, `application/profiling/service.py`, `application/recipes/service.py`, `application/transforms/service.py`, `application/jobs/reconcile.py`.
- Lazy where Polars allows (`src/dataloaderpp/engines/transforms.py`, `engines/recipes.py`): row counts, the dry-run sample (scan, head, sink) and steps that only select or rename columns run lazily. Steps that need the table and their result side by side (cells changed, quarantine) stay eager; the benchmark shows their peak.
- `src/dataloaderpp/core/profiling.py`: `ProfileOptions.depth` (`auto`, `full` or `light`; default `auto`) and `ProfileOptions.wide_columns` (default 100): `auto` profiles at `light` depth above that many columns. `DatasetProfile.depth` records which was used (stored profiles without it read as `full`).
- `src/dataloaderpp/engines/profiling.py`: the per-column shape (values, distinct, lengths, type matches) is computed for up to 25 columns per query. `light` skips numeric summaries, date ranges and top values; counts, types, distinct values, lengths and flags stay exact or sampled as before.
- `src/dataloaderpp/cli/commands/profiles.py`: `dlpp profile --depth auto|full|light`.
- `src/dataloaderpp/ui/data_view.py`: the profile's method label adds "light" when it is ("Exact, light: no number summaries, date ranges or top values").
- `scripts/measure_scale.py` (new): runs the real `dlpp` import, profile, recipe and export commands in their own processes on a synthetic CSV and reports seconds and peak memory per stage; no values.

## Out of scope

- Encryption of artifacts at rest (DEC-04 interim rule; before 1.0).
- Running transforms out of core for tables larger than memory: the benchmark records where the eager steps peak; anything beyond goes to the backlog with numbers.
- Windows and macOS measurements: owed with the CI run; the numbers here are Linux only.
- Concurrent use of one workspace by two processes beyond what `commit` and `recover` need (the `tmp/` emptying on open is unchanged).

## Constraints

- No new library. `hashlib.file_digest` and Polars `scan_parquet`/`sink_parquet` are already available.
- Stored artifacts, their checksums and every existing record stay readable; no state.sqlite migration unless a record needs a column (none planned).
- Benchmarks are local measurements, never CI gates; they run under the `benchmark` marker or the script.
- Synthetic data only; logs keep IDs, counts and sizes, never values.
- Tests that must not change: all existing tests. Assertions that may change, and why: tests that call `put_artifact` with bytes keep working; a test that counts files in `tmp/` after a run may see none where it saw some.

## Decisions made before starting

- Venkat, Dec 14 ("Go with that"): staging, commit, rollback and startup recovery aligned with the INT-036 journal; streaming writes and checksums; lazy execution where Polars allows; batched wide-table profiling with configurable depth; benchmarks at 100K x 30, 1M x 30, 5M x 50 and 1M x 300, not run as CI gates; each point checked against the code first.
- Files are moved into place before the commit, so a crash can only leave a file without a row (removed on the next open), never a row without a file.
- `wide_columns` default 100 and 25 columns per profile query: picked from the 1M x 300 measurement; both are options, not constants in the UI.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/models.py
- src/dataloaderpp/core/workspace.py
- src/dataloaderpp/core/profiling.py
- src/dataloaderpp/infrastructure/workspace/store.py
- src/dataloaderpp/application/workspaces/service.py
- src/dataloaderpp/application/imports/service.py
- src/dataloaderpp/application/transforms/service.py
- src/dataloaderpp/application/recipes/service.py
- src/dataloaderpp/application/profiling/service.py
- src/dataloaderpp/application/exports/service.py
- src/dataloaderpp/application/diffs/service.py
- src/dataloaderpp/application/preview/service.py
- src/dataloaderpp/application/jobs/service.py
- src/dataloaderpp/application/jobs/reconcile.py
- src/dataloaderpp/engines/export.py
- src/dataloaderpp/engines/preview.py
- src/dataloaderpp/engines/profiling.py
- src/dataloaderpp/cli/commands/profiles.py
- src/dataloaderpp/cli/exit_codes.py
- src/dataloaderpp/ui/data_view.py
- scripts/measure_scale.py
- tests/unit/test_artifact_commit.py
- tests/unit/test_artifact_recovery.py
- tests/unit/test_profiling_depth.py
- tests/unit/test_streaming_reads.py
- tests/unit/test_measure_scale.py
- tests/**

## Departures

- `engines/transforms.py` and `engines/recipes.py` did not change. Row counts were already lazy and the dry-run sample already reads only its rows; a step that only selects or renames still runs on the whole table, as the other steps do. Running steps out of core is out of scope; the benchmark numbers for it are in `evidence/benchmarks.md` and in the backlog.
- The export engine (`engines/export.py`) streams instead: it scans the table lazily and sinks it to the file, and hashes the file in pieces. Not in the first scope list; it removes the export peak.
- Batched shape queries were built and measured, then dropped: at 1M x 30 the profile took 12.2 s against 9.6 s, at 1M x 300 the shapes took 100 s against 74 s with five times the memory. What is batched is the null and blank count (17.6 s and 3.7 GB down to 8 s and 0.4 GB at 1M x 300), and duplicate rows are found by a whole-row hash first (9.1 GB down to 2.6 GB at the profile's peak). The red run shows the first name of the constant, `SHAPE_BATCH`.
- `engines/preview.py`: `load_table` also takes a path, so the Data page reads the table file in place.
- `sha256_file` reads 1 MiB pieces itself rather than `hashlib.file_digest`, so the piece size is a named constant and testable.
- `cli/exit_codes.py`: `artifact_staging` maps to refused, as every typed error must.
- A job result file arrives as bytes from Salesforce, so `store_result` keeps `add_artifact(bytes)` and passes its job result row with it, in one commit.
- The Data page label is "Exact, light" (or "Sampled: N rows, light"), shorter than the wording first planned.
- The test file for the scale script is `test_measure_scale.py`, named like `test_measure_profile.py`; it holds a small gate run and the four sizes under the `benchmark` marker.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_artifact_commit.py | several files and their record land together; a failure on the second file or the record leaves no row, no file and no record; a staged file that changed after hashing is refused; a staged path outside `tmp/` is refused; a live artifact is never overwritten | `commit` missing |
| tests/unit/test_artifact_recovery.py | a file in `artifacts/` with no row is removed on open, a live one is kept; recovery waits for a commit in progress | orphan kept |
| tests/unit/test_streaming_reads.py | `artifact_path` returns a read-only checked path; a changed file is refused; import, transform, recipe run and job result each write their files and record in one commit (a failure injected before the commit leaves nothing) | missing methods; partial state left |
| tests/unit/test_profiling_depth.py | `auto` picks `light` above `wide_columns`; `light` has no numeric summary, range or top values and the same counts, types, distinct and lengths as `full`; batched counts equal per-column counts; `depth` defaults to `full` for an old stored profile; the CLI option | `depth` unknown |
| tests/unit/test_measure_scale.py | a small run reports every stage; a failed stage keeps the ones before; `benchmark` marker: the four sizes | script reported no partial result |

## Done when

- [ ] Every writer stores its files and record in one commit; a failure before the commit leaves nothing behind
- [ ] Startup recovery removes orphan artifact files and never one being committed
- [ ] No service reads a whole table into memory as bytes to run an engine on it
- [ ] Profiling a 1M x 300 table is faster than the baseline and its depth is recorded and shown
- [ ] Benchmarks at 100K x 30, 1M x 30, 5M x 50 and 1M x 300, before and after, in `evidence/benchmarks.md`
- [ ] Full gate green (`bash scripts/check.sh`)
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
