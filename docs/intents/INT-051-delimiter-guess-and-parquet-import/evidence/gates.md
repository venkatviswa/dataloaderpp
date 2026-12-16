# INT-051 gate run

Code in one commit: d2febc7. Cloud workspace, Linux x86_64, CPython 3.14.6, DuckDB 2.0.1, Polars 2.2.0, Dec 13, 2026: `bash scripts/check.sh` passed 10 of 11 gates. Tests: 1,498 passed, 2 skipped. mypy strict, ruff, import contracts and core branch coverage green; `engines/delimiter_guess.py`, `engines/parquet_import.py`, `application/imports` and `cli/commands/imports.py` at 100%. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI. The engine tests also pass with `PYTHONTZPATH=/nonexistent` (no zone data, as on Windows): DuckDB converts time zones with its own bundled data.

GitHub Actions: not run. GitHub stopped starting jobs on Dec 13 (spending limit), and Venkat chose to keep building on local checks; INT-051 is listed in docs/delivery/ci-owed.md.

## Done when

- `dlpp import` guesses, reports and lets `--delimiter` override: `tests/unit/test_cli_offline.py` (each candidate, comma file, typed override, disagreeing lines), `tests/unit/test_delimiter_guess.py` (25 cases), `tests/unit/test_cli_parity.py`.
- Parquet into two immutable `RAW_RESTRICTED` artifacts, every value as text: `tests/unit/test_parquet_engine.py` (32 value-to-text cases plus nulls, enums, row groups, zero rows, names), `tests/unit/test_import_service.py`, `tests/unit/test_cli_offline.py`.
- Malformed, oversized and unsupported files refused with fixed texts: `tests/unit/test_parquet_engine.py`, `tests/security/test_malicious_inputs.py` (not Parquet, truncated, corrupted footer, dictionary-encoded size bomb).
- No column name, value or file name in `state.sqlite`: `tests/security/test_import_state_has_no_values.py`; none on the terminal: `tests/security/test_cli_offline_output_has_no_values.py`.
- Linux CI: owed (docs/delivery/ci-owed.md).

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] The default delimiter changed from comma to `auto`. A comma file still imports as before; a file whose lines all split the same way on an earlier candidate in the order (for example tab) now uses that one. The text and JSON result always say which delimiter was used.
- [Security] DuckDB's error text can quote the file, so every DuckDB error becomes the fixed `parquet_invalid` text. The size checks run before anything is written; the declared-size check runs before any data is read.
- [Bugs] The text size pass reads the file once more before converting it. Memory stays bounded; time doubles on large files (BACKLOG: streaming imports).

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
