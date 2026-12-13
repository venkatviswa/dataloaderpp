# INT-029: .sdl and Excel mapping import

- **Release:** 0.3.0 (connected read)
- **SPEC IDs:** VAL-09 (Data Loader `.sdl` import), VAL-10 (Excel mapping sheet), CLI-15 (file-based editing), CLI-08 (no values on stdout)
- **ADRs touched:** none
- **Size:** two days part-time, one commit for the code, one for the docs
- **Status:** in progress
- **Mockup:** none

## Why

Most people moving from Salesforce Data Loader already have `.sdl` mapping files, and many teams keep their field mappings in a spreadsheet. Importing either into a DataLoader++ mapping file saves retyping and mistakes. The import never guesses: a line or row it cannot read is reported with its number and left out, and the result is an ordinary mapping file that is checked like any other.

## Scope

- `src/dataloaderpp/core/mapping_import.py`:
  - `ImportProblem(code, line)` with the codes below; `MappingImport(mapping, problems, skipped_rows)`.
  - `HeaderMap`: which sheet header stands for each template header, for a sheet that does not use the template's headers; a small JSON file the user writes once and passes again.
  - The Excel template headers: Source Column, Target Object, Target Field, Transform, Constant, Lookup/Translation Key, Notes.
- `src/dataloaderpp/engines/sdl_import.py`: `parse_sdl(data, options, *, describe=None)`, where `ImportOptions` holds the mapping ID, object, operation, upsert key and direction:
  - Java properties lines as Data Loader writes them: `#` and `!` comments, `=` or `:` as the separator, backslash escapes (`\ `, `\:`, `\=`, `\\`, `\t`, `\n`, `\uXXXX`).
  - Import files have the source on the left; `direction="export"` reads the reverse.
  - A source in double quotes is a constant; a constant may fill several comma-separated fields.
  - A target written as `Relationship:Field`, or `Object:Relationship.Field` for a field that can point to several objects (Data Loader's external ID syntax), becomes the reference field with a `lookup` when a describe is given.
- `src/dataloaderpp/engines/mapping_sheet.py`: `read_mapping_sheet(source, options, *, headers=None, sheet=None)`: one entry per row whose Target Object is the chosen object or blank; rows for other objects are skipped and counted. Values only (formulas read as their saved values), through INT-010's guarded workbook reader; macros are never run.
- `src/dataloaderpp/engines/xlsx_import.py`: the guarded workbook reader is made public for the sheet import (no behaviour change).
- `src/dataloaderpp/cli/commands/mapping.py`, `cli/main.py`: `dlpp mapping import FILE --object NAME --operation OP --out MAPPING.json [--format sdl|xlsx] [--direction import|export] [--sheet NAME] [--headers FILE] [--external-id-field NAME] [--mapping-id ID]` (format from the file's suffix unless given; mapping ID defaults to the object and operation, such as `account-insert`). Writes the mapping file to `--out` (never to stdout, since constants can be record values) and prints the entry count, the skipped rows and each problem as its code and line number. Exits 1 when any problem was reported; writes nothing and exits 1 when no entry could be imported. Never overwrites a file. `cli/exit_codes.py` gains the new errors.

Errors (nothing is imported): a sheet without a Target Field header or without both Source Column and Constant headers, or with a header matched twice (`mapping_headers_missing`); an `.sdl` file over 1 MiB (`mapping_too_large`); more than 2,000 entries (`mapping_import_too_large`); an output file that already exists (`mapping_out_exists`).

Problems (code: meaning; the line or row is left out, and its number is the file's line or the sheet's row as Excel shows it):

| Code | Meaning |
|---|---|
| `line_invalid` | No separator, an empty side, a bad escape or a continued line (`.sdl`) |
| `name_invalid` | A target or relationship that is not an API name |
| `columns_to_many_fields` | A column (not a constant) mapped to several comma-separated fields; the spec allows this for constants only |
| `relationship_unresolved` | `Relationship:Field` with no describe given, an unknown relationship, a polymorphic one without its object, or an object it cannot point to |
| `constant_invalid` | An `.sdl` constant with no letter or digit (Data Loader requires one) |
| `constant_not_allowed` | A constant in a delete mapping (constants are for insert, update and upsert) |
| `entry_invalid` | An entry the mapping contract refuses: a column named like the lineage column, a name or constant over its length limit |
| `source_and_constant` | A sheet row with both Source Column and Constant |
| `no_source` | A sheet row with a target but neither Source Column nor Constant |
| `no_target` | A sheet row with a source or constant but no Target Field |
| `transform_not_imported` | A sheet row with a Transform; transforms belong in recipes and are not guessed |
| `lookup_key_invalid` | A Lookup/Translation Key not written as `Object.Field` |

## Out of scope

- Checking the imported mapping against the org's describe: that is `check_mapping` (INT-026), run by `dlpp mapping check` in INT-032. The import keeps unknown fields so that check reports them.
- Translation-table keys beyond `Object.Field` (owners, record types): INT-030.
- Writing a header map from the GUI: INT-031.
- `.sdl` files from other tools than Salesforce Data Loader; `.xls` (no reader, as decided for INT-010).
- Reading a describe from the CLI: until INT-032 gives `dlpp mapping` a connected environment and its schema cache, the command imports without one and relationship targets are reported as `relationship_unresolved`. The engines take a describe now.

## Constraints

- Engines import `core` only; openpyxl is already approved; no new library.
- No value from the file in a problem, error, output line or log: codes and line numbers only. The mapping file itself is a workspace artifact.
- Size caps: `.sdl` 1 MiB (as the mapping file); workbooks use INT-010's caps; at most 2,000 entries (the mapping limit).
- Deterministic: the same file and options give the same mapping file and problems.
- Tests that must not change: all existing tests.

## Decisions made before starting

- A line or row with a problem is left out and reported; the rest are imported. Nothing is fixed up or guessed.
- Comments, blank lines and the Notes column are ignored. Text is trimmed; a blank cell is no value.
- A constant keeps its text exactly as written between the quotes.
- `--operation` and `--object` come from the user, since neither format records them reliably. `--external-id-field` is needed for upsert, as in any mapping file.
- The `.sdl` reader takes UTF-8, and falls back to Latin-1 (what Java properties files used before Java 9) when the bytes are not UTF-8.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/mapping_import.py
- src/dataloaderpp/engines/sdl_import.py
- src/dataloaderpp/engines/mapping_sheet.py
- src/dataloaderpp/engines/xlsx_import.py
- src/dataloaderpp/cli/commands/mapping.py
- src/dataloaderpp/cli/main.py
- src/dataloaderpp/cli/exit_codes.py
- tests/unit/test_core_mapping_import.py
- tests/unit/test_sdl_import.py
- tests/unit/test_mapping_sheet.py
- tests/unit/test_cli_mapping_import.py
- tests/security/test_mapping_import_keeps_no_values.py

## Departures

- None from the plan. Decided while building, and recorded in design.md: the separator is the first unescaped `=`, and only a line without one splits on `:` (so `Relationship:Field=column` in an export file reads as Data Loader writes it); a quoted constant runs to its closing quote, so spaces, `=` and `:` inside need no escape; sheet cells are trimmed, constants included.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| `tests/unit/test_core_mapping_import.py` | header map parses, refuses unknown template headers and repeats | module missing |
| `tests/unit/test_sdl_import.py` | Data Loader sample files (import and export direction), escapes, constants to several fields, relationship syntax with and without describe, every problem code, comments, Latin-1 | module missing |
| `tests/unit/test_mapping_sheet.py` | template sheet, header map, other objects skipped, formulas as values, every sheet problem code, missing headers | module missing |
| `tests/unit/test_cli_mapping_import.py` | writes `--out`, prints counts and problem codes, exit 1 on problems, never prints a constant | command missing |
| `tests/security/test_mapping_import_keeps_no_values.py` | planted values in constants and columns never appear in problems, errors, output or logs | module missing |

## Done when

- [x] Both formats import to a valid mapping file; every problem code has a test
- [x] Rows for other objects skipped and counted; formulas read as values; macros never run
- [x] `dlpp mapping import` writes the file and reports codes and line numbers only (security test)
- [x] Full gate green on local checks (the network-blocked audit excepted); CI run owed while Actions is stopped
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated
