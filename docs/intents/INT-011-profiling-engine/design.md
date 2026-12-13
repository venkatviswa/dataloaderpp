# INT-011 design

## Problem

Every column of an imported table is text. The profile has to say what each column holds and what it looks like, quickly at 1M rows, with exact counts where they matter, labelled samples elsewhere, and no record value unless asked.

## Options considered

| Option | For | Against |
|---|---|---|
| Polars expressions on the Parquet table | Already a dependency | Reads outside the workspace's locked DuckDB; a second engine to keep in step with the console later |
| DuckDB SQL in the workspace database | The same locked connection as import; spills to the workspace `tmp/`; fast aggregates | SQL strings to build, so names must be quoted |
| Approximate distinct counts | Less memory | Not needed at 1M rows (1.7 GB peak exact); every figure would need a label |

## Chosen approach

DuckDB SQL. One scan of the whole table gives exact row, null and blank counts for every column. Per column, one aggregate query over the non-blank values gives the distinct count, lengths and how many values match each type pattern; a number or date query follows only for numeric or date columns. Types: the type with the highest share of matching values (ties keep the narrower type); below one half the column is text; between one half and all, the dominant type is kept and the column is flagged mixed format.

With a sample size set and a larger table, the sample is the rows with the smallest hash of their lineage number. Unlike `USING SAMPLE … REPEATABLE`, this is the same on any thread count, and the workspace connection can't change its thread setting (INT-007 lock). Floats are rounded to nine decimals so parallel sums give identical profiles.

## Interfaces

- `core.profiling`: `ProfileOptions`, `InferredType`, `ColumnFlag`, `Method`, `NumericSummary`, `ValueCount`, `ColumnProfile`, `DatasetProfile`, `ProfileNotATableError`, port `ProfileStore`.
- `engines.profiling.profile_table(con, table, options) -> DatasetProfile`.
- `application.profiling.ProfileService.profile(workspace_id, artifact_id, options, *, active_client) -> ProfileResult`; `STEP_VERSION = "profile/1"`.
- `bootstrap.profile_service(environ)`.
- `scripts/measure_profile.py --rows --columns --sample --out`.

## Risks and how the tests cover them

- Wrong counts: `test_exact_counts_of_rows_nulls_and_blanks`, `test_sampled_is_labelled_and_counts_stay_exact`.
- Values leaking: `test_top_values_only_when_asked`, `tests/security/test_profile_holds_no_values.py`, `test_logs_carry_ids_and_counts_only`.
- Unstable output: `test_sampled_is_labelled_and_counts_stay_exact` profiles twice and compares.
- Hostile column names: `test_awkward_column_names` (a quote and a space).
