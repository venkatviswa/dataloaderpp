# INT-015 design

## Problem

Twenty cleaning operations must run on tables of a million rows, each leaving a new table with lineage, and five of them can meet values they cannot convert. Every failing row must be found exactly, so `block` can refuse the run, `quarantine` can move the rows aside with a reason and `skip` can drop and count them, without the operation's own values (fill values, maps, patterns) reaching state or logs.

## Options considered

| Option | For | Against |
|---|---|---|
| DuckDB SQL, as the profiler | One engine for reads; the workspace connection's file rules | Per-row failure detection needs `TRY_CAST` and a reason per column as SQL text; time zone rules need the ICU extension, which needs Venkat's yes |
| Polars expressions | Typed casts, strict versus non-strict comparison, its own time zone data (no `tzdata` on Windows), regex and date parsing built in | Reads files outside the DuckDB lock, so the service holds the lock and works only in `tmp/` |
| Python row by row | Simplest | 1M rows too slow |

## Chosen approach

Polars, eager, on Parquet files in the workspace's `tmp/` while the service holds the workspace lock. Operations that cannot fail map to one expression per column. The five that can fail build, per column, a converted value and a reason expression (`cast_integer`, `cast_decimal`, `cast_boolean`, `parse_date`, `parse_datetime`, `time_not_in_zone`, `time_ambiguous_in_zone`, `parse_decimal`, `unmapped_value`). A row fails when any reason is set; the first failing column is named in the quarantine file.

- Text is trimmed before a cast. A decimal is checked against `^[+-]?[0-9]+(\.[0-9]{1,scale})?$` before it is cast, because Polars rounds extra places; extra places are a failure.
- A naive date-time is localized twice, once with ambiguous times set to null and once with the earliest reading, so a DST gap and a DST overlap get different reasons.
- Zone names are shape-checked in core and checked against Polars' zone data in the engine.
- The profiler reads typed columns as text, so a transformed table can be profiled.

## Interfaces

- `core.transforms`: the 20 operation models, `Operation` (discriminated on `op`), `ErrorStrategy`, `TransformResult`, `TransformRecord`, `TransformStore`, `can_fail`, `OPERATION_NAMES` and nine error classes.
- `engines.transforms.apply_operation(source: Path, target: Path, quarantine: Path, operation: Operation) -> TransformResult`; `schema_hash(path) -> str`; `FAILED_COLUMN`, `REASON_COLUMN`.
- `application.transforms.TransformService.apply(workspace_id, artifact_id, operation, *, active_client, authorize_skip=False) -> TransformRun(table, quarantine, result)`; `is_table(step_version)`.
- `bootstrap.transform_service(environ)`; `FileWorkspaceStore.record_transform` and `list_transforms`; state migration 3.

## Risks and how the tests cover them

- A failure missed or invented: engine tests per reason, and a seeded property test that survivors plus quarantined rows equal the input.
- Silent rounding or overflow: decimal and Int64 boundary tests.
- Time zone mistakes: DST gap and overlap tests in New York, and a round trip UTC to five zones (including Lord Howe's half-hour DST) and back.
- Values leaking: the security test plants cell, fill, map and pattern values and scans state, the log and the blocked error.
