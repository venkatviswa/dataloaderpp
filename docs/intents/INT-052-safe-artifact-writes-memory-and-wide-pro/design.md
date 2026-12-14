# INT-052 design

## Problem

The outside review (Dec 14, triaged with Venkat) found four gaps, each checked against the code at 3dd02c1:

1. An artifact file was written straight to its final name, and its row and the record that names it (import, transform, recipe run, job result) went in through separate transactions. A crash between them left a file without a row, or a row without its record. Recovery only emptied `tmp/`.
2. Every engine got its input as bytes (`read_artifact`), written again to a scratch copy, and every writer read its output back as bytes to hash and store it. The 1M x 30 baseline peaks at 2.2 GB; a 1M x 300 import and a 5M x 50 recipe run were killed out of memory on a 15 GB machine.
3. Profiling counted nulls and blanks for every column in one query and found duplicate rows with a `DISTINCT` over the whole row; at 1M x 300 those two hold 3.7 GB and 9.1 GB. Numeric summaries and top values for 300 columns take 37 of its 126 seconds.
4. There were no measurements past 1M rows.

## Options considered

| Option | For | Against |
|---|---|---|
| A write-ahead journal of artifact operations, replayed on open | Handles any crash order | A second log beside `state.sqlite`; more code than the problem needs |
| Rows first, then files, then COMMIT, all under one `BEGIN IMMEDIATE` (chosen) | One transaction; a crash can only leave files with no live row, which recovery removes under the same lock | Holds the write lock while files move (renames in one folder, so short) |
| Keep bytes but stream them in chunks | Small change | Still copies each table once per step |

## Chosen approach

- Writers stage files in the workspace `tmp/` and hand them to `WorkspaceService.add_artifacts(staged, records)`, which calls `FileWorkspaceStore.commit`. `commit` hashes each file in 1 MiB pieces and fsyncs it before taking the lock, then under `BEGIN IMMEDIATE`: inserts each artifact row (a clash is `ArtifactExistsError` before any file moves), inserts each record through `_insert_record`, moves each file to `artifacts/<id>` with `os.replace`, makes it read-only, fsyncs the folder and commits. Any failure rolls back and removes the moved files.
- `recover` (on open) empties `tmp/`, then under `BEGIN IMMEDIATE` removes every file or folder in `artifacts/` that no live row names. Because `commit` holds the same lock until COMMIT, recovery never sees a file mid-commit.
- Readers call `artifact_path`, which checks the checksum as a stream and returns the read-only file; engines read it where it is. Writers commit inside `store.database()`, so another process opening the workspace (which empties `tmp/`) waits on the DuckDB lock.
- The export engine scans the table lazily and sinks it to the file; its checksum is read from the file in pieces.
- Profiling counts nulls and blanks 25 columns per query (`COUNT_BATCH`), and finds duplicate rows by grouping a hash of the whole row first, comparing values only among rows that share a hash, so the count stays exact. Each column's shape stays one query: DuckDB reads only that column and runs it in parallel, and one query for 25 columns measured slower (100 s against 74 s for the shapes at 1M x 300) and held five times the memory. `ProfileOptions.depth` (`auto`, `full`, `light`) and `wide_columns` (100): `light` skips numeric summaries, date ranges and top values; `auto` is light above `wide_columns`. `DatasetProfile.depth` records it; an older stored profile reads as `full`.

## Interfaces

- `core.models.sha256_file(path) -> str`, `HASH_CHUNK`.
- `core.workspace.StagedArtifact(artifact, path)`, `ArtifactStagingError` (exit code refused).
- `WorkspaceStore.commit(folder, staged, records=())`, `artifact_path(folder, artifact_id) -> Path`, `put_artifact(folder, artifact, content, records=())`.
- `WorkspaceService.add_artifacts(workspace_id, staged, records=(), *, active_client)`, `artifact_path(...)`, `add_artifact(..., records=())`.
- `engines.profiling.COUNT_BATCH`; `ProfileOptions.depth`, `wide_columns`; `DatasetProfile.depth`.
- `dlpp profile --depth auto|full|light`; the JSON result gains `depth`, the text head shows it.
- `engines.preview.load_table(bytes | Path)`.
- `scripts/measure_scale.py --rows --columns --out [--keep]`.

## Risks and how the tests cover them

| Risk | Test |
|---|---|
| A failure part-way leaves a file or a row | `test_artifact_commit.py` (record fails, second move fails), `test_streaming_reads.py` (import, transform, recipe run), `test_job_service.py` (result) |
| Recovery deletes a file being committed | `test_artifact_recovery.py::test_recovery_waits_for_a_commit_in_progress` |
| A crash after the move leaves a stray file | `test_a_commit_interrupted_before_its_end_is_cleaned_on_open` |
| A staged path escapes `tmp/`, or a live artifact is overwritten | `test_a_staged_file_outside_tmp_is_refused`, `test_a_live_artifact_is_never_overwritten` |
| Batched counts give other numbers | `test_batched_counts_equal_one_column_alone` (1, 24, 25, 26, 61 columns) |
| The hashed duplicate count is wrong | `test_duplicate_rows_treat_nulls_alike_and_blanks_apart`, `test_duplicate_rows_in_a_wide_table` (0, 1, 10 repeats in 75 columns) |
| Engines quietly fall back to bytes | `test_streaming_reads.py` fails any table `read_artifact` |
