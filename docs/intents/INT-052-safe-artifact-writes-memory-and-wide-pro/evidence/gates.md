# INT-052 gate run

Code in one commit: e21ec9b. Cloud workspace, Linux x86_64, CPython 3.14.6, DuckDB 2.0.1, Polars 2.2.0, PySide6-Essentials 6.12.1, Dec 14, 2026: `bash scripts/check.sh` passed 10 of 11 gates. Tests: 3,536 passed, 2 skipped, 5 deselected (`live` and `benchmark`). mypy strict, ruff, import contracts and core branch coverage green; `application/imports`, `application/transforms` and `engines/export.py` at 100%, `engines/profiling.py` 96%, `infrastructure/workspace/store.py` 94% (the misses are platform branches and `OSError` paths during cleanup). The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run (spending limit since Dec 13; Venkat chose to keep building on local checks). INT-052 is listed in docs/delivery/ci-owed.md. The four benchmark sizes run only under the `benchmark` marker, never in CI (evidence/benchmarks.md).

## Done when

- Files and record in one commit, nothing left after a failure: `tests/unit/test_artifact_commit.py` (record fails, second move fails, changed staged file, path outside `tmp/`, live artifact never overwritten), `tests/unit/test_streaming_reads.py` (import, transform, recipe run), `tests/unit/test_job_service.py` (job result).
- Startup recovery removes orphans and never a file being committed: `tests/unit/test_artifact_recovery.py`, including a commit in progress and a commit interrupted before its end.
- No service reads a table into memory as bytes for an engine: `tests/unit/test_streaming_reads.py` fails if any table is read through `read_artifact`; the export sinks lazily (`tests/unit/test_export_engine.py`).
- Profiling at 1M x 300: the engine went from 126 s and 9.0 GB to 117 s and 2.6 GB at full depth and 81 s at light depth (`auto` picks light above 100 columns). The old CLI flow never reached the profile at this size, because its import was killed, so the comparison is the engine on its own (evidence/benchmarks.md). Depth is recorded on the profile, printed by `dlpp profile` and shown on the Data page (`tests/unit/test_profiling_depth.py`, `tests/unit/test_ui_data_view.py`).
- Benchmarks before and after at the four sizes: evidence/benchmarks.md. The 5M x 50 and 1M x 300 imports now finish; the recipe run at both sizes is still killed for lack of memory (BACKLOG: out-of-core steps).
- Red run: evidence/red-run.md.

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] Batched shape queries were planned and measured slower; they were dropped for batched null counts and a hashed duplicate count (intent.md, Departures).
- [Security] A staged path must be a plain file inside the workspace `tmp/`; a symlink or a path outside is refused before anything moves. The duplicate count compares values wherever hashes repeat, so a hash collision cannot hide or invent a duplicate.
- [Bugs] `commit` hashes each staged file a second time after the service hashed it, so a file changed in between is refused. That costs one more read of each file; at 1M x 30 the flow stays within the run-to-run noise.
- [Bugs] The CLI profile at 1M x 300 peaks at 10 GB against 2.6 GB for the engine alone on another table; not explained yet (BACKLOG: workspace DuckDB memory limit).

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
