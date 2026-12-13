# INT-029 design

## Problem

People moving from Salesforce Data Loader have `.sdl` mapping files, and many teams keep field mappings in a spreadsheet. Both should become DataLoader++ mapping files without retyping, and without the import quietly reading a line in a way the user did not mean. Constants in these files can be record values, so nothing from them may reach output, errors or logs.

## Options considered

| Option | For | Against |
|---|---|---|
| Java's `Properties.load` rules exactly | Same reading as Data Loader | Unescaped spaces silently end a key: `Account Name=Name` becomes column `Account` mapped to `Name=Name`; `Account:Key__c=col` splits on the colon |
| Strict reader that reports anything Java and a person would read differently | No silent misreading; the rest of the file still imports | A few hand-written lines Data Loader accepts are reported instead |
| Fix up lines (guess the meaning) | Fewest problems | Breaks VAL-09's "never guessed" |

## Chosen approach

The strict reader. Each line is split on the first unescaped `=` (only a line without one splits on `:`), so `Rel:Field=column` in an export file reads as Data Loader writes it, escaped or not. A quoted constant runs to its closing quote, so spaces, `=` and `:` inside it need no escape. A key with an unescaped blank inside, a continued line, an unknown escape or a `\u` without four hex digits is `line_invalid`. Values are trimmed; a constant keeps its text between the quotes exactly and needs a letter or digit (Data Loader's rule). Several comma-separated targets are allowed for a constant only.

Relationship targets: `Relationship:Field` resolves to the reference field whose relationship name matches (case ignored) when it points to one object; `Object:Relationship.Field` names the object for a field that can point to several. Without a describe, or when the name or object does not fit, the line is `relationship_unresolved`. Unknown plain fields are kept, because `check_mapping` (INT-026) reports them with their readiness.

Sheets: the header row is the first row of the used block. Headers are compared trimmed, inner spaces collapsed, case ignored. A header map replaces only the template headers it names; a header that matches two keys, or two columns that match one key, stops the import (`mapping_headers_missing`), as does a missing Target Field or a sheet with neither Source Column nor Constant. Rows are checked in a fixed order (other object, transform, target, source and constant, name, lookup key, delete constant, contract), and the row number reported is the one Excel shows. The workbook goes through INT-010's guarded reader, now exposed as `read_used_block`.

Both readers build entries through one helper, so a column named like the lineage column or a value over the contract's limits is `entry_invalid` in both. The CLI writes the file to a hidden partial file and links it to `--out`, which fails if a file appeared meanwhile, so an existing file is never replaced.

## Interfaces

- `core.mapping_import`: `ImportOptions`, `Direction`, `ImportProblem`, `MappingImport`, `HeaderMap`, `parse_header_map`, `TEMPLATE_HEADERS`, `HEADER_KEYS`, `IMPORT_PROBLEM_CODES`, `default_mapping_id`, `entry`, `assemble`, errors `MappingHeadersMissingError`, `MappingImportTooLargeError`, `MappingOutExistsError`.
- `engines.sdl_import.parse_sdl(data, options, *, describe=None) -> MappingImport`.
- `engines.mapping_sheet.read_mapping_sheet(source, options, *, headers=None, sheet=None) -> MappingImport`.
- `engines.xlsx_import.read_used_block(source, options) -> (SheetInfo, first_row, rows)`.
- `dlpp mapping import FILE --object --operation --out [--format] [--direction] [--sheet] [--headers] [--external-id-field] [--mapping-id]`.

## Risks and how the tests cover them

- Silent misreading of a line: the `test_problem_lines_are_left_out` and `test_escapes_separators_and_constants` cases in `tests/unit/test_sdl_import.py`.
- Values leaking: `tests/security/test_mapping_import_keeps_no_values.py` (problems, logs and command output in text and JSON).
- Hostile workbooks: the INT-010 guards are reused unchanged; `test_a_damaged_workbook_is_refused`.
- Overwriting a user's file: `test_an_existing_file_is_never_overwritten`, `test_a_file_that_appears_while_importing_is_not_replaced`.
