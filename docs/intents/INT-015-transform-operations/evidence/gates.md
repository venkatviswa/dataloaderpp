# INT-015 gate run

Code in two commits: 540f9c5 (operations, engine, service) and abd50fd (tests keep zone-aware values in Polars, for Windows). Cloud workspace, Linux x86_64, CPython 3.14.6, Polars 2.2.0, Dec 13, 2026, at abd50fd: `bash scripts/check.sh` passed 10 of 11 gates. Tests: 1,103 passed, 2 skipped. mypy strict: no issues in 51 files. Import contracts: 7 kept. Core branch coverage at least 90%. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

The same suite also passes locally with `PYTHONTZPATH=/nonexistent` and no `tzdata` package, which matches a Windows machine without zone data.

GitHub Actions:

| Run | Commit | Result |
|---|---|---|
| Gate 49132055397 | 540f9c5 | Failed on Windows only: 3 engine tests and 100 property cases turned zone-aware values into Python datetimes, which needs `tzdata` on Windows. macOS and the Ubuntu headless job passed. |
| Performance 49132055324 | 540f9c5 | Green (ran because the profiler changed; profiling numbers unchanged in kind) |
| Gate 49132436346 | abd50fd | Green: full gate on windows-latest and macos-latest, dependency audit included, and the headless CLI jobs |

## 1M rows (local, not a CI job)

Synthetic table: lineage, a padded name column and an amount column with one bad value in 50. Report: `transform-1m-linux.json`.

| Operation | Seconds | Rows out | Rows quarantined |
|---|---|---|---|
| `trim` on one column | 0.17 | 1,000,000 | 0 |
| `cast` to integer, `quarantine` | 0.23 | 980,000 | 20,000 |

Peak process memory 368 MB. Target in the intent: under 30 seconds.

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] §7.2 names `normalize_email`; not built here (backlog). `exclude` drops a column from the new table; export omission (`exclude_from_payload`) is INT-019.
- [Security] Operation parameters can be record values: state keeps a SHA-256 of the operation's JSON, the log marks only the operation name as safe, and error messages carry no column names (the name stays on the error object for the caller). Planted-value test covers state, log and the blocked error.
- [Bugs] The engine reads the whole table into memory (fine at 1M rows, 368 MB); streaming is left with the CSV streaming backlog row.
