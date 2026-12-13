# INT-019 design

## Problem

A column marked `exclude_from_payload` has to stay in every later table (for matching and lineage) and be left out of every export, however many steps come between. Exports also have to write dates the way Salesforce reads them and leave a record without holding values or the path.

## Options considered

| Option | For | Against |
|---|---|---|
| Marks in the Parquet file's key-value metadata | Belong to the artifact and its checksum; carried by the engine with no new store; a quarantine file can keep them too | Every write in the engine must pass them on |
| A `state.sqlite` row per artifact | Queryable | Column names in state (ENC-06 keeps them out); a second place to keep in step with the artifact |
| Rename marked columns with a prefix | Visible in the grid | Changes the user's column names and breaks later steps that name them |

## Chosen approach

Marks are a JSON list under `dataloaderpp.exclude_from_payload` in the file metadata, in table order. `apply_operation` reads them from the input and writes them on the output, renaming with `rename`, dropping with the column, and adding the new columns of `derive_copy`, `split` and `concatenate` when their source is marked, so a copy can't carry a left-out field into an export. A table with no marks gets no key, so earlier artifacts keep identical bytes.

The export engine leaves out the lineage column and the marked columns, converts every date-time to UTC (a date-time with no zone is refused; no step makes one), writes a temporary file beside the target and renames it into place. CSV uses Polars' writer: UTF-8, no BOM, header, minimal quoting, `\n`, empty for null, dates `%Y-%m-%d`, date-times `%Y-%m-%dT%H:%M:%S%.3fZ`. Parquet keeps native types and drops the metadata.

## Interfaces

- `core.transforms.NullColumns`, `ExcludeFromPayload`; `core.recipes.NullColumnsStep`, `ExcludeFromPayloadStep`.
- `engines.transforms.PAYLOAD_EXCLUDED_KEY`, `payload_excluded(path) -> list[str]`, `copy_rows(source, target, rows)`.
- `core.exports`: `ExportFormat`, `ExportWarning`, `format_for(path)`, `ExportResult`, `ExportManifest`, `ExportRecord`, `ExportStore`, five errors.
- `engines.export.export_table(source, target, fmt, *, overwrite=False) -> ExportResult`.
- `application.exports.ExportService.export(workspace_id, artifact_id, path, fmt, *, active_client, overwrite=False) -> ExportRun` (`path`, `manifest_path`, `manifest`, `warnings`); `bootstrap.export_service`.
- `FileWorkspaceStore.record_export`, `list_exports`; state migration 6.

## Risks and how the tests cover them

- A marked field leaks through a copy or rename: `test_whole_field_engine.py` covers every structural path, and the security test checks the hidden value is absent from the file.
- Wrong date format or zone: `test_csv_formats_for_salesforce` converts a Paris time to UTC with milliseconds; the Parquet test checks the UTC type. Both build zoned values with Polars, so they pass without system zone data.
- Half-written files: `test_a_failed_write_leaves_no_partial_file`.
- Path or values in state and logs: `test_export_keeps_no_values.py` plants a folder name and record values.
