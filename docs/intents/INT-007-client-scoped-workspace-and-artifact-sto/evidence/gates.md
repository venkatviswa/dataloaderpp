# INT-007 gate run

Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 13, 2026, at commit a696e56 (part 2). `bash scripts/check.sh`: 10 of 11 gates passed. Tests: 602 passed, 2 skipped. Import contracts 7 kept. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions:

| Run | Commit | Job | Result |
|---|---|---|---|
| Gate 49123180172 | b856d5e (part 1) | Full gate (windows-latest, macos-latest), headless CLI | Green |
| Gate 49125786767 | a696e56 (part 2) | Full gate (windows-latest, macos-latest), headless CLI (ubuntu-latest, windows-latest) | Green, dependency audit included |
| Spike packaging 49125786668 | a696e56 | Wheels for DuckDB and Polars import and run on Windows and macOS, one-folder bundle builds | Green |

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] STO-07: `data.duckdb` exists from create; nothing writes tables into it until INT-009.
- [Security] DuckDB reads and writes only inside the workspace's `artifacts/` and `tmp/`; ATTACH of another file, LOAD, INSTALL and every later SET are refused. `ATTACH ':memory:'` still works, which reaches no file.
- [Security] The database file is owner-only on POSIX; on Windows it inherits the owner-only folder.
- [Bugs] Polars and DuckDB exchange tables through Parquet files in `tmp/` or `artifacts/`; in-memory exchange would need pyarrow, which is not a dependency. Noted under Departures.
