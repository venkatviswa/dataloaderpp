# INT-011 gate run

Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 13, 2026, at commit 5e654ac. `bash scripts/check.sh`: 10 of 11 gates passed. Tests: 686 passed, 2 skipped. Import contracts 7 kept. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions:

| Run | Commit | Job | Result |
|---|---|---|---|
| Gate 49129966319 | 5e654ac | Full gate (windows-latest, macos-latest), headless CLI (ubuntu-latest, windows-latest) | Green, dependency audit included |
| Performance 49129966454 | 5e654ac | Profile 1M rows by 30 columns (windows-latest, macos-latest) | Green |

## 1M rows by 30 columns (SPEC §14 dataset scale)

Synthetic table from `scripts/measure_profile.py`: ten column kinds (unique key, integer with nulls, decimal, date, datetime, boolean, category, free text, text with blanks, Salesforce-like ID), three of each. Exact profile, no sample. Reports: `profile-*.json`.

| Machine | Profile seconds | Peak process memory | §14 target (peak RAM at most 4 GB) |
|---|---|---|---|
| GitHub windows-latest (x64, 4 vCPU) | 35.3 | 1,304 MB | Met |
| GitHub macos-latest (arm64, 3 vCPU) | 16.9 | 1,700 MB | Met |
| Cloud workspace (Linux x64, 4 vCPU) | 12.6 | 1,673 MB | Met |

The runners are smaller than the §14 baseline (8 cores, 16 GB). §14 sets no time target for profiling; Windows is the slowest and is the one to watch when the grid and profile view (INT-014) adds progress and cancel.

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] Numeric minimum, maximum and quantiles are kept with include values off as aggregates, per §6 ("redacted or aggregate data"); text values appear only as top values, and only when asked.
- [Security] Column names are quoted as identifiers and the table path as a literal; the security test plants values and a column name and scans the stored profile, `state.sqlite` and the log.
- [Bugs] One aggregate query per column (30 scans at 30 columns); fine at 1M rows. Batching is an option if wider files are slow.
