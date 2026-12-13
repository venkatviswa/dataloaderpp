# INT-009: CSV import

- **Release:** 0.2.0 (offline studio)
- **SPEC IDs:** EXP-01, §5.2, ENC-06, STO-07
- **ADRs touched:** none
- **Size:** two days part-time, one commit for the engine and service, one for the docs
- **Status:** in progress
- **Mockup:** none

## Why

Every offline flow starts with a file. This turns a CSV into two immutable artifacts in a workspace, the source bytes and a parsed table, with every value kept exactly as written, so later steps never lose a leading zero or confuse a blank with a null.

## Scope

- `src/dataloaderpp/core/imports.py`: frozen `CsvOptions` (encoding `utf-8`, `utf-16` or `latin-1`; one-character delimiter and quote, which must differ; header on or off; skip malformed lines on or off, default off), `RejectedLine` (line number and a reason code, never the line), `ParsedCsv` (rows, column names, rejected lines), `CsvImport` (dataset ID, source and table artifacts, rows, columns, rejected lines), `ImportRecord` (what `state.sqlite` keeps) and typed errors `CsvMalformedError` (line numbers and reason codes only), `CsvEncodingError`, `CsvEmptyError`, `CsvReservedColumnError`; a `WorkspaceStore` addition for the workspace database, its scratch folder and the import record.
- `src/dataloaderpp/engines/csv_import.py`: `parse_csv(connection, source, target, options)` reads the CSV through the workspace's locked DuckDB with every column as text, an unquoted empty field as null and a quoted empty field as an empty string, writes a Parquet table with a lineage column `__dlpp_row` (1, 2, 3 … in file order) and collects rejected lines as line number plus reason. DuckDB's own error text, which quotes the line, never leaves the engine.
- `src/dataloaderpp/application/imports/`: `ImportService.import_csv(workspace_id, source_path, options, *, active_client)`: active workspace of the active client only; copies the file into the workspace scratch folder, parses it, stores the source bytes and the table as `RAW_RESTRICTED` artifacts (table's parent is the source), records the import (source checksum, options, column count, rejected count, step version) in `state.sqlite`, empties its scratch files, logs IDs and counts only.
- `src/dataloaderpp/infrastructure/workspace/`: state migration 2 adds the `imports` table (never deleted, no names, no values); `FileWorkspaceStore` gains `scratch(folder)` and `record_import`.
- `src/dataloaderpp/bootstrap.py`, `src/dataloaderpp/cli/exit_codes.py`: wiring and the new error codes.

## Out of scope

- `dlpp import` on the command line: INT-019, with the other offline commands.
- XLSX (INT-010), Parquet import (V1), type inference and casts (INT-011, INT-015).
- Other encodings: DuckDB reads more only through an extension, which the workspace lock refuses.
- Locale-aware parsing: every value stays text, so no locale is applied or stored.
- Streaming very large files: the source and table pass through memory once each when stored (BACKLOG).

## Constraints

- `core` stays standard library and Pydantic; only `engines` and `infrastructure` import DuckDB; `application` reaches the database through the `WorkspaceStore` port (import-linter).
- `state.sqlite` keeps no file name, column name or value (ENC-06); a security test plants values, column names and a file name and scans it after an import.
- Error messages and logs never quote a line, a value, a column name or the file name.
- DuckDB reads only inside the workspace (`artifacts/` and `tmp/`), so the file is copied into `tmp/` first (INT-007 lock).
- Tests use synthetic files written by the tests; no real data.
- Tests that must not change: everything already built. Assertions that may change, and why: `test_workspace_store` and `test_core_workspace` read `STATE_SCHEMA_VERSION`, which becomes 2.

## Decisions made before starting

- Strict by default: one malformed line refuses the whole import with the line numbers and reasons. With skip malformed on, the good lines import and the result lists the rejected line numbers and reasons.
- Both artifacts are `RAW_RESTRICTED`; the table is a `__dlpp_row` lineage column plus every source column as text.
- A source column named `__dlpp_row` is refused rather than renamed.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/imports.py
- src/dataloaderpp/core/workspace.py
- src/dataloaderpp/engines/*
- src/dataloaderpp/application/imports/*
- src/dataloaderpp/infrastructure/workspace/*
- src/dataloaderpp/bootstrap.py
- src/dataloaderpp/cli/exit_codes.py
- tests/unit/test_core_imports.py
- tests/unit/test_csv_engine.py
- tests/unit/test_import_service.py
- tests/unit/test_workspace_store.py
- tests/unit/test_workspace_service.py
- tests/unit/test_cli_exit_codes.py
- tests/security/test_import_state_has_no_values.py
- tests/fixtures/csv/*

## Departures

- The header is read with Python's `csv` module and passed to DuckDB as explicit columns, with DuckDB's dialect sniffer off. The sniffer reported a broken quote as an encoding problem with no line number. Recorded in design.md.
- The scope and archive refusals are WorkspaceService's own (`WorkspaceScopeError`, `RegistryArchivedError`), so an import is refused exactly as adding an artifact is.
- `BUILD_STATUS.md`: regenerated when INT-009 started, so it rode along in the code commit.
- `tests/unit/test_workspace_service.py` changed: the state schema version it reads is now `STATE_SCHEMA_VERSION` (2), not 1.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_core_imports.py | Options defaults and refusals (two-character delimiter, delimiter equal to quote, unknown encoding); errors carry codes and quote no value | No module `core.imports` |
| tests/unit/test_csv_engine.py | Leading zeros and IDs kept as text; unquoted empty is null, quoted empty is empty string; quoted delimiter and newline inside a value; header off names columns; latin-1 and UTF-16 decode; wrong encoding refused; too many columns, missing columns and an unterminated quote refused with line numbers and no value in the message; skip malformed keeps the good lines and lists the rest; lineage column in file order; reserved column refused; empty file refused; header-only file gives zero rows | No module `engines.csv_import` |
| tests/unit/test_import_service.py | Two artifacts stored, table's parent is the source, both RAW_RESTRICTED, checksums match; import record kept; scratch emptied after success and failure; another client's workspace refused like a missing one; archived workspace refused; logs carry IDs and counts only | No module `application.imports` |
| tests/security/test_import_state_has_no_values.py | After imports with planted values, column names and file name, `state.sqlite` holds none of them | No module `application.imports` |

## Done when

- [x] A CSV imports into a source artifact and a parsed table artifact, both immutable and `RAW_RESTRICTED`, with encoding, delimiter, quote and header controls
- [x] Leading zeros, IDs and blanks kept exactly; null and empty string stay different
- [x] Malformed files refused with line numbers and reasons, never a value; skip malformed imports the good lines and lists the rest
- [x] Source checksum, options, schema size and step version recorded in `state.sqlite`, which holds no value, column name or file name
- [x] Full gate green (`bash scripts/check.sh`) and the Windows and macOS gate job green
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
