# INT-010 design

## Problem

EXP-01 asks for XLSX import with sheet selection, and T-06 asks that a hostile workbook can neither run anything nor exhaust the machine. The rest of the offline studio reads a Parquet table with a lineage column and every value as text, so a workbook has to land in exactly that shape.

## Options considered

| Question | Options | Chosen |
|---|---|---|
| Reader | openpyxl read-only; DuckDB's spreadsheet extension; Polars' Excel reader (needs another engine) | openpyxl read-only, values-only: the reader the SPEC names, no extension for the workspace lock to refuse, no new engine (Venkat's yes, Dec 13) |
| Formulas | Recalculate; read the value Excel last saved | The saved value. Recalculating means running the workbook's logic; a formula never calculated reads as empty (BACKLOG: count such cells) |
| Which rows and columns | Everything from A1; the used block | The used block: leading and trailing empty rows and columns trimmed, inner empty rows kept as all-null rows. Many sheets start below a title or leave column A empty |
| How numbers and dates become text | Excel's display format; fixed rules | Fixed rules (intent.md): display formats depend on locale and are not reliable in read-only mode. Leading zeros survive only when the cell holds text, which is how Excel stores them |
| Where the sheet name goes | `state.sqlite`; only the result | Only the result and the terminal; state keeps the number. A sheet name can name a client or a person (ENC-06) |
| `.xls` | A second library (xlrd); refuse with advice | Refuse with "save as .xlsx": no extra dependency, and the coordinator's note to Venkat on Dec 13 said the same |

## Chosen approach

`engines/xlsx_import.py` first reads the file's first eight bytes (an OLE header means `.xls` or a password-protected workbook) and the zip directory (more than 10,000 entries or 1 GiB declared uncompressed is refused before any XML is parsed; `zipfile` never inflates past a member's declared size). openpyxl then opens it with `read_only=True, data_only=True, keep_links=False`. Every exception openpyxl or the XML parser can raise on a damaged file becomes `XlsxInvalidError`, whose text is fixed. `reset_dimensions()` is called before reading because a workbook's stated dimension can be wrong, and the ragged rows that come back are trimmed and padded into the used block.

`cell_text` turns each value into text: bool before int (bool is an int in Python), whole floats up to 2^53 without a decimal point, other floats by `repr` (shortest round trip), naive date-times at midnight as dates, durations as total hours. The header row goes through the CSV name rule, moved into `engines/_names.py` so both engines share it.

`ImportService.import_xlsx` follows `import_csv` line for line: scope and archive checks, a copy in `tmp/` under the workspace database lock, two `RAW_RESTRICTED` artifacts (table's parent is the source, step version `xlsx_import/1`), a record in the new `xlsx_imports` table and a log event with IDs, counts and the sheet number. The artifact-storing half of both imports moved into `_store_pair`.

## Interfaces

- `core.imports`: `XlsxOptions`, `SheetInfo`, `ParsedXlsx`, `XlsxImport`, `XlsxImportRecord`, `MAX_XLSX_UNCOMPRESSED`, `MAX_XLSX_ENTRIES`, `XlsxInvalidError`, `XlsxTooLargeError`, `XlsxSheetNotFoundError`, `XlsxEmptySheetError`, `XlsxReservedColumnError`; `ImportStore.record_xlsx_import`, `list_xlsx_imports`.
- `engines.xlsx_import`: `cell_text(value)`, `read_sheets(source)`, `parse_xlsx(source, target, options, *, max_uncompressed=...)`.
- `application.imports.ImportService.import_xlsx(...)`, `ImportService.list_sheets(source)` (static), `XLSX_STEP_VERSION`.
- Commands: `dlpp import FILE` with `--sheet`, `--sheet-number`; `dlpp sheets FILE`.

## Risks and how the tests cover them

- Something in the workbook runs or is fetched: `tests/security/test_malicious_inputs.py` (external entity, entity expansion, a macro part that never reaches the table).
- A zip bomb or a huge part list exhausts memory: refused from the zip directory before parsing, same file.
- A value, sheet name or file name leaks: `tests/security/test_import_state_has_no_values.py` (state) and `tests/security/test_cli_offline_output_has_no_values.py` (terminal), plus fixed error texts checked in the malicious-input tests.
- Numbers or dates change on the way to text: `tests/unit/test_xlsx_engine.py`, one case per rule.
