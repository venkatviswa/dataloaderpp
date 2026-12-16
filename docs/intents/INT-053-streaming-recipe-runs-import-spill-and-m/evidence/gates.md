# INT-053 gate run

Code in one commit: dbeb87f. Cloud workspace, Linux x86_64, CPython 3.14.6, DuckDB 2.0.1, Polars 2.2.0, PySide6-Essentials 6.12.1, Dec 14, 2026: `bash scripts/check.sh` passed 10 of 11 gates. Tests: 4,061 passed, 2 skipped, 5 deselected (`live` and `benchmark`). mypy strict, ruff, import contracts and core branch coverage green (`core/resources.py` 100%). The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run (spending limit since Dec 13; Venkat chose to keep building on local checks). INT-053 is listed in docs/delivery/ci-owed.md. The four benchmark sizes run only under the `benchmark` marker, never in CI (evidence/benchmarks.md).

## Done when

- 5M x 50 and 1M x 300 recipe runs finish, peaks before and after: evidence/benchmarks.md (killed at 13.6 GB before; 17 s / 1.4 GB and 26 s / 1.4 GB after).
- 1M x 300 import peak before and after: 11.0 GB to 7.0 GB.
- Every existing transform, recipe, duplicate and preview test passes unchanged; the new engine also matches the old one (kept as `tests/unit/_eager_transforms.py`) on random tables: `test_streaming_steps.py` (44 cases x 6 seeds) and `test_dedup_spill.py` (14 cases x 12 seeds).
- A run that won't fit is refused with `resource_low` before it starts and stores nothing: `test_resource_guard.py`, `test_resource_guard_services.py`.
- Red run: evidence/red-run.md.

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] `conflict_groups` stays in Polars on the Prepare screen's sample; the transform service (one step from that screen) has no guard, since it works on samples (intent.md, Departures).
- [Security] Every name and path in the duplicate step's SQL goes through the quoting helpers; the guard's message holds sizes only, never a file name or value. A hash collision can't drop a row: every pair the hash calls copies is compared value by value first, and a test forces collisions.
- [Bugs] A step now reads its input two or three times (counts, output, quarantine). At every size above it is still faster than before.
- [Bugs] Found and not fixed here: a Parquet import of about 1,000 columns or more is refused, because its size check is one long expression (BACKLOG). The duplicate step had the same limit and is fixed.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
