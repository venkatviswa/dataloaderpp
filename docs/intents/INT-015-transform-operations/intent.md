# INT-015: Transform operations

- **Release:** 0.2.0 (offline-studio)
- **SPEC IDs:** PREP-01, PREP-02, PREP-03, PREP-05; §7.2 error strategy; LDS-04 (time zones, never the laptop's); ENC-06
- **ADRs touched:** none
- **Size:** two to three days part-time, one commit for the code, one for the docs
- **Status:** in progress
- **Mockup:** none

## Why

After import and profile, the next job is cleaning: trim and fix text, rename and drop columns, cast types, fill blanks, filter rows, read dates and decimals the way the source wrote them, and map values. Each operation is a typed command, so a recipe (INT-016) can list and replay them, and each run leaves a new table with lineage instead of changing the old one.

## Scope

- `core/transforms.py`: one Pydantic model per operation, a discriminated union on `op`, each with `version: 1`. The error strategy `on_error` is `block` (default), `quarantine` or `skip`. `TransformResult` counts (rows in, rows out, rows quarantined, rows skipped, cells changed). Errors with codes and no values: `transform_blocked` (count and up to 10 lineage row numbers), `transform_skip_not_authorized`, `transform_not_a_table`, `transform_column_missing`, `transform_column_exists`, `transform_column_type`, `transform_fill_type`, `transform_bad_zone`, `transform_bad_pattern`. The `TransformStore` port.
- Operations (PREP-01): `trim`, `collapse_whitespace`, `change_case` (upper, lower, title), `replace` (literal), `regex_replace` (pattern checked when the operation is built), `split` (into named columns, fixed count; extra pieces stay in the last), `concatenate` (into a new column with a separator; null policy `skip` or `null`).
- Operations (PREP-02): `rename`, `reorder`, `exclude` (drops from this table; `exclude_from_payload` for export is INT-019), `derive_copy` (copy a column under a new name), `cast` to `text`, `integer`, `decimal` (scale 0 to 18), `boolean` (true and false spellings given) with `on_error`.
- Operations (PREP-03): `blank_to_null`, `fill_null` (literal value), `filter_rows` (keep rows where one column is or is not null, equals or does not equal a value, or matches or does not match a pattern; several conditions joined by all or any).
- Operations (PREP-05): `parse_date` and `parse_datetime` (one or more explicit formats tried in order; a datetime needs a source time zone, an IANA name, unless the format carries an offset; the result is UTC), `convert_time_zone` (shows a date-time column in another named zone; the instant is unchanged, so it cannot fail; DST gaps and overlaps are failures of `parse_datetime`), `parse_decimal` (decimal separator `.` or `,`, optional grouping separator, scale), `map_values` (old to new; unmapped values `keep`, `null` or follow `on_error`).
- `engines/transforms.py`: `apply_operation(source, target, quarantine, operation) -> TransformResult` with Polars. The lineage column `__dlpp_row` stays first and is never changed; a table without it is refused. Failing rows under `quarantine` go to a second file with the lineage, the failing column's name and a reason code, and leave the output; under `skip` they leave the output and are only counted.
- `application/transforms/`: `TransformService.apply(workspace_id, table_artifact_id, operation, *, authorize_skip=False)`. It reads the table through the workspace service, runs the engine in the workspace's `tmp/`, stores the output as a `DERIVED_RESTRICTED` table artifact (parent = input, same dataset, step version `transform/<op>/1`) and, when rows were quarantined, a quarantine artifact with the output as its parent. State migration 3 adds a `transforms` table: output and input artifact IDs, operation name and version, a SHA-256 of the operation's JSON, strategy, counts and time. The operation's own values (fill values, maps, patterns) never go into state or logs.
- `ProfileService` also accepts tables made by a transform, so a cleaned table can be profiled.
- `bootstrap.transform_service`, exit code entries for the new error codes.

## Out of scope

- Recipes, step lists, replay, preview diff, undo and redo: INT-016 and INT-018 (PREP-06).
- Exact duplicates (PREP-04): INT-017. Joins (PREP-07): V1.
- `normalize_email` and other business rules: backlog; `derive` with expressions beyond a copy: backlog.
- CLI commands for transforms: INT-019. Screens: INT-018.
- Locale packs (month names in other languages): backlog; formats are explicit.

## Constraints

- No new libraries: Polars and the standard library only. Property tests use seeded `random` cases, not a property-testing package (that would need Venkat's yes).
- Never the laptop's time zone: a naive datetime without a named source zone is refused when the operation is built.
- Time zone names are checked by Polars (it carries its own zone data), not `zoneinfo`, which has no data on Windows without the `tzdata` package.
- Messages, logs and state hold IDs, operation names, column positions or names the user typed, and counts; never cell values, fill values, map entries or patterns.
- Every run makes a new artifact; the input is never changed.
- Tests that must not change: all existing. Assertions that may change: `test_profile_service` refusal case, now refusing only tables from neither step.

## Decisions made before starting

- Engine: Polars on scratch Parquet files (typed expressions; strict and non-strict casts compared to find failing rows), not DuckDB SQL.
- `block` refuses the whole run and writes nothing. `quarantine` writes both files. `skip` needs `authorize_skip=True` on the call, otherwise `transform_skip_not_authorized` before any work.
- Cast failures: a non-null value whose non-strict cast is null. A null or blank input stays null and is not a failure.
- Output class `DERIVED_RESTRICTED` for tables and quarantine files, like the profile.
- Booleans: default spellings true/false, yes/no, 1/0, case-insensitive; the operation can replace them.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/transforms.py
- src/dataloaderpp/engines/transforms.py
- src/dataloaderpp/application/transforms/__init__.py
- src/dataloaderpp/application/transforms/service.py
- src/dataloaderpp/application/profiling/service.py
- src/dataloaderpp/infrastructure/workspace/state_migrations.py
- src/dataloaderpp/infrastructure/workspace/store.py
- src/dataloaderpp/bootstrap.py
- src/dataloaderpp/cli/exit_codes.py
- tests/unit/test_core_transforms.py
- tests/unit/test_transforms_engine.py
- tests/unit/test_transforms_properties.py
- tests/unit/test_transform_service.py
- tests/unit/test_profile_service.py
- tests/unit/test_cli_exit_codes.py
- tests/unit/test_workspace_store.py
- tests/security/test_transform_state_has_no_values.py
- BUILD_STATUS.md

## Departures

- `src/dataloaderpp/engines/profiling.py`: a transformed table has typed columns, and the profile's blank check (`trim`) only takes text, so the profiler now reads every column as its text form. Found by the chained-run service test.
- A source artifact handed to `TransformService` raises the new `transform_not_a_table`, not `profile_not_a_table`, so the message names transforms; the scope list above says so.
- `tests/unit/test_profile_service.py` and `tests/unit/test_workspace_store.py` did not need to change.
- Windows CI showed that turning zone-aware values into Python datetimes needs `tzdata`; a second commit (abd50fd) keeps them in Polars in the tests, and a backlog row covers the grid.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_core_transforms.py | Each operation parses from JSON by `op`; bad regex, unknown zone shape, naive datetime without zone, scale out of range refused; error codes | ModuleNotFoundError: dataloaderpp.core.transforms |
| tests/unit/test_transforms_engine.py | Each operation on a small table; lineage first and unchanged; block, quarantine and skip; missing or clashing column | ModuleNotFoundError: dataloaderpp.engines.transforms |
| tests/unit/test_transforms_properties.py | Seeded cases: text operations keep nulls null and row count fixed; cast to integer and back to text returns the digits; parse then format a date returns the input; UTC to zone and back is the identity | ModuleNotFoundError |
| tests/unit/test_transform_service.py | New artifact with parent and step version; quarantine artifact; skip refused without authorization; other client refused; record in state; profile of a transformed table | ModuleNotFoundError: dataloaderpp.application.transforms |
| tests/security/test_transform_state_has_no_values.py | Planted cell, fill and map values absent from state, logs and errors | ModuleNotFoundError |

## Done when

- [x] All 20 operations above have engine tests, and every operation that can fail has a block, quarantine and skip test.
- [x] A 1M-row table through `trim` and `cast` to integer locally in under 30 seconds (recorded in evidence; no CI job).
- [x] Full gate green (`bash scripts/check.sh`) and CI green on Windows and macOS.
