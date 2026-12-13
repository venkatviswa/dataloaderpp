# INT-051: Delimiter guess and Parquet import

- **Release:** 0.2.0 (offline studio)
- **SPEC IDs:** EXP-01, EXP-07 (Parquet import, pulled from V1 into the MVP), T-06, ENC-06, CLI-02, CLI-08
- **ADRs touched:** none
- **Size:** two days part-time, one commit for the code, one for the docs
- **Status:** in progress
- **Mockup:** none (the confirm step on the import screen comes with the screen intents)

## Why

Venkat, Dec 13: "Yes add guessing and also include parquet in mvp". Load files arrive with comma, tab, semicolon, pipe or tilde delimiters, and users should not have to know which before importing; and teams that already keep data as Parquet should be able to bring it in without converting to CSV first.

## Scope

- `src/dataloaderpp/core/imports.py`: `DelimiterGuess` (the delimiter, whether every sampled record split the same way, how many records were checked; never a value), `DELIMITER_CANDIDATES` (comma, tab, semicolon, pipe, tilde, caret, in that order of preference), `ParquetImport`, `ParquetImportRecord` (artifact IDs, source checksum, column count, step version, time; never a column name, value or file name), `MAX_PARQUET_UNCOMPRESSED` and typed errors `ParquetInvalidError`, `ParquetTooLargeError`, `ParquetUnsupportedColumnError` (column positions only), `ParquetReservedColumnError`; `ImportStore` gains `record_parquet_import` and `list_parquet_imports`.
- `src/dataloaderpp/engines/delimiter_guess.py`: `guess_delimiter(source, encoding, quote)` reads at most 64 KiB, decodes with the chosen encoding, drops a record cut off by the sample's end, and splits up to 100 records with each candidate using the chosen quote. The pick is the first candidate, in order of preference, that splits every sampled record into the same number of fields, two or more. If none does, the pick is the candidate whose most common field count (two or more) covers the most records, marked not consistent; if no candidate splits any record, the pick is comma (one column), marked consistent.
- `src/dataloaderpp/engines/parquet_import.py`: `parse_parquet(con, source, target, *, max_uncompressed)` with the workspace's locked DuckDB: the file's declared uncompressed size is checked from its metadata first, then the size of the text the table would hold is counted in one streaming pass, then every column becomes text by fixed rules (below) and the table is written as Parquet with the `__dlpp_row` lineage column in file order.
- `src/dataloaderpp/application/imports/service.py`: `ImportService.guess_delimiter(source_path, *, encoding, quote)` (static, reads the user's file, no workspace) and `ImportService.import_parquet(workspace_id, source_path, *, active_client)` (same scope, archive, scratch-copy, artifact and logging rules as the other imports, step version `parquet_import/1`).
- `src/dataloaderpp/infrastructure/workspace/`: state migration 8 adds the `parquet_imports` table (never deleted); `FileWorkspaceStore.record_parquet_import` and `list_parquet_imports`.
- `src/dataloaderpp/cli/commands/imports.py`: `--delimiter` defaults to `auto`, which guesses; a typed delimiter overrides. A CSV result gains `delimiter` (`used`, `guessed`, `consistent`) and the text names it ("comma", "tab", "semicolon", "pipe", "tilde", "caret" or the character) and says that `--delimiter` changes it. `.parquet` files import with no options: CSV-only, workbook-only and `--no-header` flags are refused. The result's `format` is `parquet`.
- `src/dataloaderpp/cli/exit_codes.py`: the new error codes.
- `pyproject.toml`: a ruff per-file ignore for the Parquet engine test, whose fixtures are SQL built from test literals.

## Value-to-text rules for Parquet

- Text, enum and UUID columns as stored; null stays null.
- Booleans: `TRUE` or `FALSE` (as for XLSX).
- Integers and decimals: their digits, a decimal keeping its declared scale (`1.50`).
- Floating point: the shortest text that reads back as the same number (`2.0`, `0.1`, `1e+20`, `nan`, `inf`).
- Dates: `YYYY-MM-DD`. Times: `HH:MM:SS[.ffffff]`. Date-times without a zone: `YYYY-MM-DDTHH:MM:SS[.ffffff]`. Date-times with a zone: converted to UTC with a trailing `Z`.
- Intervals: DuckDB's text (`26:00:00`, `1 day 02:00:00`).
- Binary, list, struct, map, union and any other type: refused, naming column positions only.

## Out of scope

- Delimiters longer than one character, and guessing the quote or the encoding.
- The confirm-or-change step on the import screen: the screen intents (the service's `guess_delimiter` is what they call).
- Recording whether a delimiter was guessed in `state.sqlite`: the import record already keeps the delimiter used.
- Parquet files split across folders, partitioned datasets and Parquet modular encryption (refused as invalid).
- Streaming very large files (the existing BACKLOG line covers all imports).

## Constraints

- `core` stays standard library and Pydantic; only `engines` imports DuckDB and Polars (import-linter). No new library.
- The guess reads only the first 64 KiB, and neither the guess nor its result holds a value (CLI-08).
- A Parquet file is untrusted input (T-06): its size is checked from metadata before any data is read; DuckDB's own error text, which can quote the file, never leaves the engine.
- `state.sqlite` keeps no column name, value or file name (ENC-06); errors and logs quote none of them.
- Existing CSV behaviour is unchanged when `--delimiter` is typed; the default changes from comma to `auto`, which still picks comma for a comma file.

## Departures

- `ParquetEmptyError` was dropped: DuckDB refuses a Parquet file with no columns before any column can be listed, so it is refused as `parquet_invalid`, whose text names that case; a file with columns and no rows imports as zero rows.
- A second size check was added: dictionary encoding lets a small file repeat one long value in every row, so the declared uncompressed size can be tiny while the text is huge. The engine counts the text the table would hold (DuckDB `strlen` over every converted column, streamed) and refuses it past the same 1 GiB limit before writing anything.
- Floating-point text is DuckDB's own shortest round trip; Parquet has no 128-bit integer, so DuckDB's `HUGEINT` is written as a double and is not a case.
- `ImportService.guess_delimiter` is static, like `list_sheets`. The CLI checks the quote and the encoding before reading the file, so a bad option stays a usage error.
- Tests changed after the red run: the 128-bit integer case was replaced by the lowest 64-bit integer (written as a quoted literal, since DuckDB parses `-9223372036854775808::BIGINT` as a negation that overflows); the refused-column test used a column named `bin`, which the word "binary" in the message contains, and now uses a distinctive name; the size bomb in the malicious-input tests is dictionary-encoded, so it is caught by the text size check and its name says "before writing"; a dictionary-encoding case was added to the engine tests.

## Tests first

- `tests/unit/test_delimiter_guess.py`: each candidate found; comma preferred on a tie; quoted delimiters ignored; a value with decimal commas in a semicolon file; colons in times never chosen; one-column file gives comma; disagreeing lines give not consistent; a record cut at 64 KiB dropped; a multibyte character cut at the boundary; UTF-16 and latin-1; wrong encoding refused without values; the guess holds no value.
- `tests/unit/test_parquet_engine.py`: every value-to-text rule; null stays null; lineage in file order over several row groups; zero rows gives zero rows; zero columns refused; reserved column refused; blank and repeated names made unique; binary and nested columns refused by position; not a Parquet file and a truncated file refused as invalid; declared size over the limit refused before reading; round trip of an INT-019 export.
- `tests/security/test_malicious_inputs.py`: Parquet cases (not Parquet, truncated, size bomb by declared size).
- `test_core_imports.py`, `test_import_service.py`, `test_workspace_store.py` (migration 8), `test_cli_offline.py` (auto guess with pipe and tab files, typed delimiter overrides, text names the delimiter, Parquet import, options refused for Parquet), `test_cli_parity.py` (guessed import equals the service with the same delimiter).
- `tests/security/test_import_state_has_no_values.py` and `test_cli_offline_output_has_no_values.py`: Parquet imports and guessed CSV imports leave no planted value in state, logs or the terminal.

## Done when

- [x] `dlpp import` guesses the delimiter by default, reports it, and `--delimiter` overrides
- [x] A Parquet file imports into a source artifact and a table artifact, both immutable and `RAW_RESTRICTED`, every value as text by the rules above
- [x] Malformed, oversized and unsupported Parquet files refused with fixed texts
- [x] `state.sqlite` keeps no column name, value or file name after Parquet imports
- [x] Full gate green on local checks (the network-blocked audit excepted); CI run owed while Actions is stopped
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, THREAT_MODEL test path, intent ledger and CHANGELOG Unreleased updated
