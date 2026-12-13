# INT-017: Exact duplicates

- **Release:** 0.2.0 (offline-studio)
- **SPEC IDs:** PREP-04 (exact duplicates by row or business key; survivor and conflicts), §7.1 duplicate rule ("never silently discard a duplicate group with conflicting values"), §7.2 (the `deduplicate_exact` step in the recipe example), AC-02
- **ADRs touched:** none
- **Size:** two days part-time, one commit for the code, one for the docs
- **Status:** in progress
- **Mockup:** none

## Why

Extracts often hold the same record twice, either as identical rows or as two rows with the same business key (an external ID, an email). This removes the identical copies, and for rows that share a key but disagree, it either stops, sets the whole group aside, or keeps one row by a stated rule and sets the others aside for review. Nothing that differs is ever dropped quietly.

## Scope

- `core/transforms.py`: a 21st operation, `DeduplicateExact` (op `deduplicate_exact`, version 1):
  - `keys`: the business key columns, or none for the whole row.
  - `survivor`: `first` (default), `last`, `latest_by`, `earliest_by` or `most_complete`. `order_by` names the column for `latest_by` and `earliest_by` and is refused for the others.
  - `on_conflict`: `block` (default), `quarantine` (the whole group is set aside) or `keep_survivor` (the survivor stays, the other rows are set aside).
  - Ties always fall back to the earliest row (lineage), so the result is deterministic.
- `TransformResult`, `TransformRecord` and `RecipeRunRecord` gain `rows_deduplicated` (identical copies removed); the counts still add up. A new error `transform_duplicate_conflict` (blocked, row count and up to 10 lineage row numbers, no values).
- `engines/transforms.py`: the operation itself.
  - Rows match when every key column is equal; a row with a null in any key column never matches.
  - In whole-row mode, every data column is the key, so there are only identical copies.
  - The quarantine file gets the reason (`duplicate_conflict` or `duplicate_not_survivor`), the first column that differs within the group, and `__dlpp_duplicate_group` (the survivor's lineage) so a reviewer can see each group together.
  - Output keeps the input's row order.
- `infrastructure/workspace/state_migrations.py`: migration 5 adds `rows_deduplicated` (default 0) to `transforms` and `recipe_runs`; `store.py` reads and writes it.
- `application/transforms` and `application/recipes`: the count is stored and logged. `engines/recipes.py` sums it.
- `core/recipes.py`: `DeduplicateExactStep`, so a recipe can use it; `recipe.schema.json` regenerated.
- Exit code for the new error.

## Out of scope

- Fuzzy duplicate candidates (PREP-08): V1, P1.
- Survivor by source precedence: needs more than one source table (joins and appends, V1). Manual survivor choice and the review screen: INT-018. Both go on the backlog.
- Case or whitespace-insensitive matching: clean the key first with `trim` and `change_case` steps.

## Constraints

- No new libraries.
- Errors, state and logs carry counts and lineage row numbers only, never a key or value.
- Same input and same step give byte-identical output.
- Tests that must not change: all existing, except the two below. Assertions that may change, and why:
  - `tests/unit/test_core_transforms.py`: the operation count goes from 20 to 21, and the counts example gains `rows_deduplicated`.
  - `tests/unit/test_transform_service.py`: the `transform.applied` log line gains `rows_deduplicated`.

## Decisions made before starting

- Default conflict strategy is `block`, matching every other operation's default.
- A row with a null key is never a duplicate (two unknown keys are not the same record); in whole-row mode nulls compare equal, since the whole row is the record.
- `most_complete` counts non-null cells; ties go to the earliest row. For `latest_by` and `earliest_by`, rows with a null `order_by` lose to rows with a value.
- The survivor of an identical group is the one the rule picks too, so its lineage row number is the one kept.
- Skip is not offered: a conflicting group always ends up in the output or in quarantine.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/transforms.py
- src/dataloaderpp/core/recipes.py
- src/dataloaderpp/schemas/recipe.schema.json
- src/dataloaderpp/engines/transforms.py
- src/dataloaderpp/engines/recipes.py
- src/dataloaderpp/application/transforms/service.py
- src/dataloaderpp/application/recipes/service.py
- src/dataloaderpp/infrastructure/workspace/state_migrations.py
- src/dataloaderpp/infrastructure/workspace/store.py
- src/dataloaderpp/cli/exit_codes.py
- tests/unit/test_core_transforms.py
- tests/unit/test_dedup_engine.py
- tests/unit/test_transform_service.py
- tests/unit/test_recipe_service.py
- tests/unit/test_core_recipes.py
- tests/unit/test_workspace_store.py
- tests/security/test_dedup_keeps_no_values.py
- BUILD_STATUS.md

## Departures

- `tests/unit/test_recipe_service.py`: the existing `recipe.ran` log assertion also gains `rows_deduplicated`.
- A dedup run's state record stores `on_error` as empty: the step has `on_conflict`, not an error strategy.
- `order_by` must be a number, date or date-time column; text is refused with `transform_column_type` (design.md).
- BUILD_STATUS.md did not change in the code commit.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_dedup_engine.py | Whole-row copies removed and counted; key duplicates that agree removed; conflicts block with count and rows; quarantine sets the whole group aside with reason, column and group; keep_survivor keeps the rule's row for each survivor rule; null keys never match; ties by lineage; order kept; same bytes twice | ImportError: DeduplicateExact |
| tests/unit/test_core_transforms.py | The operation parses; `order_by` required for `latest_by` and `earliest_by`, refused otherwise; counts with `rows_deduplicated` add up | ImportError or ValidationError |
| tests/unit/test_transform_service.py | Service stores the table and quarantine, records and logs `rows_deduplicated` | KeyError or AttributeError: rows_deduplicated |
| tests/unit/test_recipe_service.py | The every-operation recipe includes a dedup step and still runs twice to identical bytes | AssertionError: operation set |
| tests/unit/test_core_recipes.py | A recipe with a `deduplicate_exact` step parses and round-trips | ValidationError |
| tests/unit/test_workspace_store.py | Migration 5 adds the column with default 0 to both tables | AssertionError |
| tests/security/test_dedup_keeps_no_values.py | Planted key and conflict values absent from the error, state and logs | ImportError |

## Done when

- [x] Identical copies are removed, conflicting groups are never dropped without a trace, and every survivor rule is covered by a test.
- [x] A recipe with a dedup step runs end to end and twice gives identical bytes.
- [x] Full gate green (`bash scripts/check.sh`) locally, every gate but the dependency audit. Linux CI is owed: GitHub Actions stopped starting jobs, and Venkat chose on Dec 13 to keep building on local checks (docs/delivery/ci-owed.md). Windows and macOS at the 0.2.0 milestone run.
