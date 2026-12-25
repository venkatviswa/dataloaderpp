# INT-019: Export and whole-field handling

- **Release:** 0.2.0 (offline-studio)
- **SPEC IDs:** PREP-09 (clean CSV and Parquet export), §2 privacy and free-text rows ("drop or null whole fields and exclude from payload only"), PRV-06 (exclude or null free text), §7.2 (`exclude_from_payload` marks columns for export omission, never deletes them), LDS-04 (date and date-time format; exports state that date-times are UTC), SQL-09 (an export carries a manifest)
- **ADRs touched:** none
- **Size:** two days part-time, one commit for the code, one for the docs. Split on Dec 13: the offline CLI commands moved to INT-050, because the export alone adds a core module, an engine and a service.
- **Status:** done
- **Mockup:** none

## Why

After cleaning a table, the user needs a file to hand to a loader or a colleague: a plain CSV or Parquet with only the columns that should leave, dates written the way Salesforce reads them, and a record of what was exported. Until masking arrives in 0.5.0, the MVP's privacy control is whole fields: drop a column, blank it out, or keep it for matching and leave it out of every export.

## Scope

- `core/transforms.py`: two operations, so the count goes from 21 to 23:
  - `null_columns` (version 1): every value in the listed columns becomes null; the column and its type stay.
  - `exclude_from_payload` (version 1): marks the listed columns. The table is unchanged, and every export leaves them out.
  - Dropping a whole column stays the INT-015 `exclude` operation.
- `engines/transforms.py`: the marks live in the table's Parquet file metadata, so they belong to the artifact and its checksum. Every operation carries them forward: a rename renames the mark, a dropped column loses it, and a column made from a marked column (`derive_copy`, `split`, `concatenate`) is marked too. Quarantine files keep the marks of the columns they hold.
- `engines/recipes.py`: a dry run's sample keeps the marks.
- `core/recipes.py`: `NullColumnsStep` and `ExcludeFromPayloadStep`; `recipe.schema.json` regenerated.
- New `core/exports.py`: `ExportFormat` (`csv`, `parquet`), `ExportResult`, `ExportRecord`, `ExportManifest`, `ExportWarning`, the `ExportStore` protocol and errors:
  - `export_not_a_table`
  - `export_target_exists`
  - `export_folder_missing`
  - `export_no_columns`
  - `export_column_type`
- New `engines/export.py`: `export_table` writes the file:
  - without the lineage column or the marked columns;
  - CSV as UTF-8 without a byte order mark, comma separated, header row, quoted only where needed, null as empty;
  - dates as `yyyy-MM-dd`, date-times converted to UTC as `yyyy-MM-ddTHH:mm:ss.SSSZ`, decimals as written, booleans as `true` and `false`;
  - Parquet with the same columns and native types, date-times in UTC, and no DataLoader++ metadata;
  - to a partial file beside the target first, then renamed into place, so a failed export leaves no half-written file.
- New `application/exports/service.py`: `ExportService.export` reads a table through the workspace service (checksum checked) and writes the file where the user chose. It refuses an existing file unless told to overwrite. It writes a manifest beside it (`<file>.manifest.json`: artifact ID and checksum, classification, format, file checksum, rows, column names written, count of columns left out, the UTC note, time), records the export in `state.sqlite` and logs `export.written`. Every 0.2.0 export carries the `unmasked` warning.
- `infrastructure/workspace/state_migrations.py`: migration 6 adds an `exports` table; `store.py` writes and lists export records.
- `bootstrap.py`: wires `ExportService`.
- `cli/exit_codes.py`: exit codes for the new errors.

## Out of scope

- `dlpp export` and the other offline commands: INT-050.
- CSV delimiter and line-ending choices (LDS-08) and the native Data Loader mapping export: INT-034 and V1.
- Masked export and the strict privacy gate: 0.6.0 (0.5.0 before the Dec 25 release order).
- Excel formula-injection guarding for CSV opened in a spreadsheet: backlog (escaping would change values a loader needs).
- Encrypted export (NBK-03, ENC rows): DEC-04, still open.

## Constraints

- No new libraries: Polars writes CSV and Parquet without pyarrow.
- State, manifest and logs carry IDs, counts, checksums and column names, never a record value or the export path.
- Same table and same format give byte-identical files.
- Tests that must not change: all existing, except:
  - `tests/unit/test_core_transforms.py`: the operation count goes from 21 to 23.
  - `tests/unit/test_recipe_service.py`: the every-operation recipe gains the two new steps.

## Decisions made before starting

- Marks are file metadata, not a column or a state row, so a table carries its own marks into recipes, quarantine and later exports.
- A column made from a marked column is marked, so a copy can't carry a left-out field into an export.
- Date-times are written in UTC even when an earlier step converted them to another zone (LDS-04). A date-time with no zone is refused with `export_column_type`; no step makes one today.
- Line endings are `\n`; Salesforce Data Loader and Bulk 2.0 both accept them (LF is Bulk's default lineEnding).
- The export path stays out of state and logs: a folder name can name a client (STO-09).

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/transforms.py
- src/dataloaderpp/core/recipes.py
- src/dataloaderpp/core/exports.py
- src/dataloaderpp/schemas/recipe.schema.json
- src/dataloaderpp/engines/transforms.py
- src/dataloaderpp/engines/recipes.py
- src/dataloaderpp/engines/export.py
- src/dataloaderpp/application/exports/__init__.py
- src/dataloaderpp/application/exports/service.py
- src/dataloaderpp/infrastructure/workspace/state_migrations.py
- src/dataloaderpp/infrastructure/workspace/store.py
- src/dataloaderpp/bootstrap.py
- src/dataloaderpp/cli/exit_codes.py
- tests/unit/test_core_transforms.py
- tests/unit/test_core_recipes.py
- tests/unit/test_core_exports.py
- tests/unit/test_whole_field_engine.py
- tests/unit/test_export_engine.py
- tests/unit/test_export_service.py
- tests/unit/test_recipe_service.py
- tests/unit/test_workspace_store.py
- tests/security/test_export_keeps_no_values.py

## Departures

- `tests/unit/test_workspace_store.py`: the migration 5 test also drops the `exports` table when it rewinds to version 4, and checks the current version instead of 5.
- `tests/unit/test_recipe_service.py`: the every-operation output assertion also checks the blanked column.
- `engines/recipes.py` keeps marks in a dry run's sample through a new `copy_rows` helper in `engines/transforms.py`.
- The zoned export tests build Paris times with Polars, not Python's zoneinfo, so they pass on Windows without the tzdata package.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_whole_field_engine.py | `null_columns` nulls every value and keeps the type; `exclude_from_payload` leaves data unchanged and marks; marks follow rename, drop, derive_copy, split, concatenate, filters, dedup and quarantine; same bytes twice | ImportError: NullColumns |
| tests/unit/test_core_transforms.py | The two operations parse; the lineage column is refused; count 23 | ImportError |
| tests/unit/test_core_recipes.py | A recipe with both steps parses and round-trips | ValidationError |
| tests/unit/test_core_exports.py | Records and manifests validate; errors carry no values | ImportError |
| tests/unit/test_export_engine.py | CSV and Parquet leave out lineage and marked columns; date, date-time (UTC from another zone), decimal, boolean and null formats; quoting; no BOM; partial file never left; naive date-time refused; nothing left to export refused; same bytes twice | ImportError |
| tests/unit/test_export_service.py | Writes file and manifest, records and logs; refuses non-tables, an existing file without overwrite and a missing folder; checksum mismatch refused; scope enforced | ImportError |
| tests/unit/test_recipe_service.py | The every-operation recipe includes the new steps and still gives identical bytes twice | AssertionError: operation set |
| tests/unit/test_workspace_store.py | Migration 6 adds the `exports` table | AssertionError |
| tests/security/test_export_keeps_no_values.py | Planted values absent from state, manifest, logs and errors; the path absent from state and logs | ImportError |

## Done when

- [x] A cleaned table exports to CSV and Parquet with only the columns meant to leave, in Salesforce's date formats, with a manifest and a state record.
- [x] A column marked `exclude_from_payload` is in every later table and in no export, through every operation and recipe.
- [x] Full gate green (`bash scripts/check.sh`) locally, every gate but the dependency audit. Linux CI is owed: GitHub Actions stopped starting jobs, and Venkat chose on Dec 13 to keep building on local checks (docs/delivery/ci-owed.md). Windows and macOS at the 0.2.0 milestone run.
