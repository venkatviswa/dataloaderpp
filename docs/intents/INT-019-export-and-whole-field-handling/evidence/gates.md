# INT-019 gate run

Code in one commit: 06b6aed. Cloud workspace, Linux x86_64, CPython 3.14.6, Polars 2.2.0, Dec 13, 2026: `bash scripts/check.sh` passed 10 of 11 gates. Tests: 1,250 passed, 2 skipped. mypy strict, ruff, import contracts and core branch coverage (core/exports.py 100%, core/recipes.py 100%, core/transforms.py 99%, the two missed lines are INT-015's) green; engines/export.py 100% from its own tests. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI. The new export, whole-field, recipe and store tests also pass with `PYTHONTZPATH=/nonexistent` (no zone data, as on Windows). A 1,000,000-row, 3-column table exported in 0.11 s to CSV and 0.07 s to Parquet.

GitHub Actions: not run. GitHub stopped starting jobs on Dec 13 (spending limit), and Venkat chose to keep building on local checks; INT-019 is listed in docs/delivery/ci-owed.md.

## Done when

- A cleaned table exports to CSV and Parquet with only the columns meant to leave, in Salesforce's date formats, with a manifest and a state record (`test_export_engine.py`, `test_export_service.py`).
- A column marked `exclude_from_payload` stays in every later table and is left out of every export, through rename, drop, reorder, copies, value steps, filters, dedup, quarantine and recipes (`test_whole_field_engine.py`, `test_every_operation_runs_end_to_end`, the security test).
- Linux CI: owed (docs/delivery/ci-owed.md).

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] PREP-09's native Data Loader mapping export and LDS-08's delimiter and line-ending choices wait for INT-034 and V1. Excel formula escaping is on the backlog: escaping would change values a loader needs.
- [Security] State and logs hold IDs, format, counts and the file checksum; the manifest adds column names, which are schema. The export path stays out of both (planted folder name). Every 0.2.0 manifest carries the `unmasked` warning, for INT-050 and the UI to show.
- [Bugs] A manifest left from an earlier export with no matching file is replaced, not refused; only the data file's name is checked for overwrite. Date-times are always written in UTC, even after `convert_time_zone`, as LDS-04 says exports do.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
