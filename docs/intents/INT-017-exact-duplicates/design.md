# INT-017 design

## Problem

Remove exact duplicates by whole row or by a business key (PREP-04), with a stated, deterministic survivor rule, and never drop a row that differs from the one kept (§7.1: "never silently discard a duplicate group with conflicting values"). The step must fit the INT-015 engine and the INT-016 recipe file as the §7.2 example writes it (`keys`, `survivor: latest_by`, `order_by`, `on_conflict: block`).

## Options considered

| Option | For | Against |
|---|---|---|
| Polars `unique(subset=keys, keep=...)` | One call | Drops rows that differ without a trace; no conflict detection; `keep` has no "latest by column" |
| Hash each row's data columns to compare contents | Fast | A hash collision would treat two different rows as identical, which is exactly the silent loss §7.1 forbids |
| Dense rank of the struct of data columns as a content ID, then window functions over the key | Exact comparison, nulls handled, one pass of window expressions | A few more expressions to read |
| Separate engine module | Smaller files | The intent named `engines/transforms.py`, and the operation shares its quarantine format |

## Chosen approach

`_deduplicated` in `engines/transforms.py`:

1. Rows with a null in any key column are set apart and kept as they are (key mode only; in whole-row mode the key is every data column and nulls compare equal).
2. Each remaining row gets a content ID (`pl.struct(data).rank("dense")`) and a count of non-null cells.
3. Rows are sorted so each group's survivor comes first (first, last, latest or earliest by `order_by` with nulls last, or most complete), always with lineage as the last tie-break, then ranked within the key with `int_range().over(keys)`.
4. Window expressions give each row its group's survivor row number, whether the group holds more than one content ID (a conflict), whether the row matches the survivor's content, and the first column, in table order, whose values differ within the group.
5. `block` raises `transform_duplicate_conflict` with the number of rows in conflicting groups and up to 10 row numbers. `quarantine` sets every row of a conflicting group aside (`duplicate_conflict`). `keep_survivor` keeps the survivor and sets aside the rows that differ from it (`duplicate_not_survivor`); rows identical to the survivor are counted as removed copies.
6. The kept rows and the null-key rows go back in lineage order; the quarantine file adds the failed column, the reason and `__dlpp_duplicate_group`.

`rows_deduplicated` joins the counts that must add up in `TransformResult`, and is stored by migration 5 (`ALTER TABLE ... ADD COLUMN ... DEFAULT 0`, so older rows read as 0) and logged by both services. `TransformDuplicateConflictError` subclasses `TransformBlockedError`, so the recipe engine reports it as `recipe_blocked` with the count and rows without new code.

A 1,000,000-row table with 700,000 keys took 1.9 s with `keep_survivor` in the cloud workspace.

## Interfaces

- `core.transforms`: `DeduplicateExact`, `TransformResult.rows_deduplicated`, `TransformRecord.rows_deduplicated`, `TransformDuplicateConflictError`.
- `engines.transforms`: `GROUP_COLUMN`; `apply_operation` handles the new operation.
- `core.recipes`: `DeduplicateExactStep`, `RecipeRunRecord.rows_deduplicated`; `engines.recipes.RecipeOutcome.rows_deduplicated`; `application.recipes.RecipeRun.rows_deduplicated`.
- State migration 5; exit code `transform_duplicate_conflict` → validation blocked.

## Departures

- `tests/unit/test_recipe_service.py`: besides the planned dedup step, the existing `recipe.ran` log assertion gains `rows_deduplicated` (the intent named only the `transform.applied` log line).
- The record of a dedup run stores `on_error` as empty: the step has `on_conflict`, not an error strategy, and its full parameters are in the stored operation hash.
- `order_by` must be a number, date or date-time column (`transform_column_type` otherwise), so text dates cannot pick a survivor by alphabetical order; parse them first.
