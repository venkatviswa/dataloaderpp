# INT-009 design

## Problem

A CSV has to reach the workspace exactly as written (leading zeros, empty strings, quoted line breaks) and in a form later steps can join and query. A malformed file must be refused by line number, never by echoing a line, because DuckDB's own error text quotes the record ("Original Line: ...").

## Options considered

| Option | For | Against |
|---|---|---|
| Polars `read_csv` | Already a dependency | No reject table; errors quote values; no latin-1 without a re-encode |
| DuckDB `read_csv` with its sniffer | One call | A broken quote fails in the sniffer with no line number and an error that talks about encoding |
| DuckDB `read_csv` with explicit columns, header read in Python | Rejects with line numbers and reason codes; strict mode; no sniffing | Header parsed twice (once in Python, once by DuckDB) |

## Chosen approach

Third option. `_header` reads the first record with Python's `csv` module in the chosen encoding and returns the column names (blank names become `columnN`, duplicates get `_1`, `_2`). DuckDB then reads every column as VARCHAR with `auto_detect=false`, `strict_mode`, `allow_quoted_nulls=false` (unquoted empty is NULL, `""` is an empty string), `ignore_errors` and `store_rejects`. Reject rows are grouped by line into `RejectedLine(line, reason)`. With rejects and `skip_malformed` off, nothing is written. Otherwise the table goes to Parquet with `__dlpp_row`, the 1-based row in file order, as its first column.

The service copies the file into the workspace's `tmp/` before parsing: the workspace database can only read its own folder (INT-007), and the copy is what gets hashed, so the stored source and the parsed table come from the same bytes. Both files are removed in `finally`.

## Interfaces

- `core.imports`: `CsvOptions`, `RejectReason`, `RejectedLine`, `ParsedCsv`, `CsvImport`, `ImportRecord`, the four errors, port `ImportStore`.
- `engines.csv_import.parse_csv(con, source, target, options) -> ParsedCsv`; `LINEAGE_COLUMN = "__dlpp_row"`.
- `application.imports.ImportService.import_csv(workspace_id, source_path, options, *, active_client) -> CsvImport`; `STEP_VERSION = "csv_import/1"`.
- `FileWorkspaceStore.scratch(folder)`, `record_import(folder, record)`, `list_imports(folder)`; state migration 2 (`imports`, never deleted).
- `bootstrap.import_service(environ)`.

## Risks and how the tests cover them

- Values changed on the way in: `test_values_kept_as_written`, `test_null_and_empty_string_stay_different`, `test_quoted_newline_and_custom_delimiter`.
- A value or name leaking into state or logs: `tests/security/test_import_state_has_no_values.py`, `test_logs_carry_ids_and_counts_only`, every malformed-file test asserts the message has no record text.
- Lineage out of order: `test_lineage_column_in_file_order` over 5,000 rows.
- Half an import stored: `test_malformed_file_stores_nothing` (no artifact, no record, `tmp/` empty).
- Whole file held in memory: accepted for 0.2.0; streaming large imports is on the backlog.
