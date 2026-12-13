# INT-010: XLSX import

- **Release:** 0.2.0 (offline studio)
- **SPEC IDs:** EXP-01, T-06, ENC-06, CLI-02, CLI-08
- **ADRs touched:** none
- **Size:** two days part-time, one commit for the code, one for the docs
- **Status:** in progress
- **Mockup:** none

## Why

Many Salesforce load files arrive as Excel workbooks. This imports one sheet of an `.xlsx` or `.xlsm` workbook into the same two immutable artifacts a CSV import makes, with every value as text, so the rest of the offline studio works on it unchanged, and nothing in the workbook ever runs.

## Scope

- `src/dataloaderpp/core/imports.py`: frozen `XlsxOptions` (a sheet by name or by 1-based number, never both; neither means the first visible sheet; header on or off), `SheetInfo` (number, name, visible), `XlsxImport` (dataset ID, source and table artifacts, rows, columns, the sheet's number and name), `XlsxImportRecord` (what `state.sqlite` keeps: artifact IDs, source checksum, sheet number, header, column count, step version, time; never a sheet name, column name, value or file name), `MAX_XLSX_UNCOMPRESSED` and typed errors `XlsxInvalidError` (not a workbook, a password-protected or Excel 97-2003 file, or XML the reader refuses), `XlsxTooLargeError`, `XlsxSheetNotFoundError` (says how many sheets there are, never a name), `XlsxEmptySheetError`, `XlsxReservedColumnError`; `ImportStore` gains `record_xlsx_import` and `list_xlsx_imports`.
- `src/dataloaderpp/engines/xlsx_import.py`: `read_sheets(source)` and `parse_xlsx(source, target, options)` with openpyxl in read-only, values-only mode. The table is the sheet's used block (leading and trailing empty rows and columns trimmed, empty rows inside it kept as all-null rows), written as Parquet with Polars: the lineage column `__dlpp_row` plus every column as text. Values become text by fixed rules (below). The zip's declared uncompressed size is checked before openpyxl opens it.
- `src/dataloaderpp/engines/_names.py`: the unique-column-name rule shared by the CSV and XLSX engines (moved out of `csv_import.py`).
- `src/dataloaderpp/application/imports/service.py`: `ImportService.import_xlsx(workspace_id, source_path, options, *, active_client)` (same scope, archive, scratch-copy, artifact and logging rules as `import_csv`, step version `xlsx_import/1`) and `ImportService.list_sheets(source_path)`.
- `src/dataloaderpp/infrastructure/workspace/`: state migration 7 adds the `xlsx_imports` table (never deleted); `FileWorkspaceStore.record_xlsx_import` and `list_xlsx_imports`.
- `src/dataloaderpp/cli/commands/imports.py`: `dlpp import` reads `.xlsx` and `.xlsm` with `--sheet NAME` or `--sheet-number N` and `--no-header`; CSV-only options with a workbook, or sheet options with a CSV, are refused; `.xls` is refused with a line saying to save it as `.xlsx`. The result gains `format` (`csv` or `xlsx`) and, for a workbook, `sheet` (number and name).
- `src/dataloaderpp/cli/commands/sheets.py`: `dlpp sheets FILE` lists a workbook's sheets (number, name, visible) without importing anything or needing a workspace.
- `src/dataloaderpp/cli/main.py`, `src/dataloaderpp/cli/exit_codes.py`: wiring and the new error codes.
- `pyproject.toml`, `uv.lock`: `openpyxl>=3.1` as an app dependency (Venkat, Dec 13: "Add both"); mypy reads openpyxl without stubs.

## Out of scope

- Excel 97-2003 `.xls` and password-protected workbooks: refused with a clear message (no second reader library).
- Recalculating formulas: a formula is read as the value Excel last saved; one never calculated reads as empty (BACKLOG: count such cells).
- Excel mapping sheets (VAL-10): INT-029.
- Delimiter guessing and Parquet import: INT-051.
- The import screen: INT-014 and later UI intents.
- Streaming very large sheets: a sheet passes through memory once (same BACKLOG line as CSV).

## Constraints

- `core` stays standard library and Pydantic; only `engines` imports openpyxl and Polars (import-linter).
- Nothing in a workbook runs: openpyxl never executes macros, read-only mode keeps no VBA, external links and defined names are not followed, and the XML parser resolves no external entity (T-06).
- `state.sqlite` keeps no sheet name, column name, value or file name (ENC-06); errors and logs quote none of them (CLI-08).
- The engine reads a copy in the workspace's `tmp/`, under the workspace database lock, like CSV.
- Tests use synthetic workbooks built by the tests; no real data.
- Tests that must not change: everything already built. Assertions that may change, and why: `STATE_SCHEMA_VERSION` readers (6 becomes 7); the INT-050 CLI test that refused XLSX now expects `.xls` refused and `.xlsx` imported; JSON results of `dlpp import` gain `format`.

## Decisions made before starting

- Sheet choice: `--sheet NAME` (exact match) or `--sheet-number N` (1-based, hidden sheets counted); neither means the first visible sheet. A hidden sheet can be named or numbered explicitly.
- The table is the used block: leading and trailing empty rows and columns are trimmed; an empty row inside the block stays as an all-null row, so lineage numbers follow the block's rows.
- Values to text: text as written; a whole number stored as a number, up to 2^53, without a decimal point (`1234`), other numbers in the shortest form that reads back the same (`0.30000000000000004`, `1e+20`); `TRUE`/`FALSE`; a date-time at midnight as `yyyy-MM-dd`, otherwise `yyyy-MM-ddTHH:mm:ss` with fractions only when present; a time as `HH:mm:ss`; a duration as hours, minutes and seconds (`26:00:00`); an empty cell as null; error values such as `#N/A` as their text.
- Limits: 1 GiB declared uncompressed size, at most 10,000 zip entries; over either, the file is refused before parsing.
- Blank or repeated header names get the CSV rule (`column3`, `Name_1`); `__dlpp_row` is refused.

## Open questions

- [x] Which reader? openpyxl, read-only (SPEC §17, Venkat's yes Dec 13).

## Files that change

- pyproject.toml
- uv.lock
- src/dataloaderpp/core/imports.py
- src/dataloaderpp/engines/*
- src/dataloaderpp/application/imports/*
- src/dataloaderpp/infrastructure/workspace/*
- src/dataloaderpp/bootstrap.py
- .importlinter
- src/dataloaderpp/cli/*
- BUILD_STATUS.md
- tests/unit/test_core_imports.py
- tests/unit/test_xlsx_engine.py
- tests/unit/test_import_service.py
- tests/unit/test_workspace_store.py
- tests/unit/test_workspace_service.py
- tests/unit/test_cli_offline.py
- tests/unit/test_cli_exit_codes.py
- tests/unit/_xlsx.py
- tests/security/test_malicious_inputs.py
- tests/security/test_import_state_has_no_values.py
- tests/security/test_cli_offline_output_has_no_values.py

## Departures

- `.importlinter`: the engines contract's name now lists openpyxl; no rule changed.
- `src/dataloaderpp/bootstrap.py`, `tests/unit/test_workspace_service.py`, `tests/unit/test_cli_exit_codes.py`: listed but untouched. The exit-code test already walks every error class in `core.imports`, and the service test reads `STATE_SCHEMA_VERSION` by name.
- `ImportService.list_sheets` is a static method, so `dlpp sheets` lists a workbook without opening the registry.
- Sheet numbers count worksheets only; chart sheets hold no data and are left out.
- Tests changed after the red run: two fixtures in `test_xlsx_engine.py` built the wrong workbook (openpyxl writes an empty string as a cell with no text, and the hidden-sheet rewrite added a second `state` attribute), and three `cell_text` cases (a duration with fractions, a negative one, a type with no rule) were added for branch coverage. The terminal scan in `test_cli_offline_output_has_no_values.py` gained a check that the workbook import succeeds, so it cannot pass by refusing; its red run is recorded separately.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_core_imports.py | `XlsxOptions` defaults, name and number both refused, number below 1 refused; new errors carry codes and quote no name | No `XlsxOptions` in `core.imports` |
| tests/unit/test_xlsx_engine.py | Every value-to-text rule; null and empty kept apart; used block trimmed, inner empty rows kept; header off names columns; blank and repeated names; sheet by name, number, first visible; hidden sheet listed and choosable; missing sheet refused with a count; empty sheet refused; header-only sheet gives zero rows; reserved column refused; lineage in order; formula read as its saved value | No module `engines.xlsx_import` |
| tests/security/test_malicious_inputs.py | Not a zip, `.xls` header, password-protected header, zip bomb by declared size, too many entries, external entity, entity expansion, a macro part never reaching the table; errors quote nothing from the file | No module `engines.xlsx_import` |
| tests/unit/test_import_service.py | XLSX: two artifacts, RAW_RESTRICTED, table's parent is the source, record kept, scratch emptied, scope and archive refusals, logs IDs and counts only; `list_sheets` | No `import_xlsx` |
| tests/unit/test_workspace_store.py | Migration 7, `xlsx_imports` round trip and never deleted | No `record_xlsx_import` |
| tests/unit/test_cli_offline.py | `dlpp import` a workbook (text and JSON, sheet options), `.xls` refused, CSV options with a workbook refused, sheet options with a CSV refused; `dlpp sheets` | `.xlsx` refused with exit 2 |
| tests/security/test_import_state_has_no_values.py | After an XLSX import with planted values, column, sheet and file names, `state.sqlite` holds none of them | No `import_xlsx` |
| tests/security/test_cli_offline_output_has_no_values.py | `dlpp import` of a workbook and `dlpp sheets` print no planted value | `.xlsx` refused |

## Done when

- [ ] One sheet of an `.xlsx` or `.xlsm` imports into a source artifact and a table artifact, both immutable and `RAW_RESTRICTED`, with sheet choice and header control, from the service and from `dlpp import`
- [ ] Every value becomes text by the rules above; formulas read as saved values; nothing in the workbook runs
- [ ] Malformed and hostile files (not a zip, `.xls`, password-protected, zip bomb, too many entries, external entity, entity expansion) are refused with a typed error that quotes nothing from the file
- [ ] `state.sqlite` keeps the sheet number, checksum and counts, and no sheet name, column name, value or file name
- [ ] Full gate green on local checks (`bash scripts/check.sh`, the network-blocked audit excepted); CI run owed while Actions is stopped
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, THREAT_MODEL test path, intent ledger and CHANGELOG Unreleased updated in the same commit
