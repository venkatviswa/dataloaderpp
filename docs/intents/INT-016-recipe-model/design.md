# INT-016 design

## Problem

A recipe must be a plain file Venkat can read, edit, diff and run again next month (PREP-06, §7.2), checked strictly enough that it can never run code or reach outside the workspace (CLI-09), and published as a JSON Schema (CLI-15). Running it must leave exactly one new table with lineage and leave the input unchanged (AC-02), and a step that fails must say which step failed without echoing any value.

## Options considered

| Option | For | Against |
|---|---|---|
| Step = `{id, operation: {...}}` | One model wraps the INT-015 union as is | Not the flat §7.2 shape; the file is harder to read and edit |
| Flat step, split `id` off in a before-validator | Flat file | The generated JSON Schema would show the wrapped shape, so the published schema would lie |
| One step class per operation, inheriting the operation and an `id` mixin | Flat file, honest schema, typed for mypy, the engine still gets a plain `Operation` | 20 short classes to keep beside the 20 operations |
| YAML files | §7.2 shows YAML | Needs PyYAML at run time, which is Venkat's call; out of scope |

## Chosen approach

One step class per operation (`TrimStep(_Identified, Trim)` and so on), joined into a discriminated union on `op`. `step_operation` strips the `id` and returns the plain operation for the INT-015 engine. `parse_recipe` reads JSON with the standard library, refuses more than 1 MiB, repeated keys and non-finite numbers, then validates with every model frozen and `extra="forbid"`. IDs are slugs, so `recipes/<recipe_id>.json` cannot leave its folder. `recipe_sha256` hashes the canonical dump (every field spelled out, keys sorted), so key order, spacing and spelled-out defaults do not change it.

The engine runs the steps one after another on Parquet files in a scratch folder, deleting each step's table once the next step has read it; per-step quarantine files stay until the service has stored them. The first failing step raises `recipe_blocked` with its position, its own error code and, for value failures, the count and up to 10 lineage row numbers. The service holds the workspace lock for the whole run, stores nothing on a block, and then stores one `recipe/1` table plus one quarantine artifact per quarantining step.

## Interfaces

- `core.recipes`: `Recipe`, `Step` and the 20 step classes, `parse_recipe`, `parse_step`, `dump_recipe`, `recipe_sha256`, `recipe_json_schema`, `step_operation`, `skips`, `add_step`, `remove_step`, `move_step`, `replace_step`, `RecipeHistory`, `RecipeRunRecord`, `RecipeStore`, five errors.
- `dataloaderpp.schemas`: `RECIPE_SCHEMA`, `render`, `published`, `write_all`; `python -m dataloaderpp.schemas` regenerates `recipe.schema.json`.
- `engines.recipes.apply_recipe(source, workdir, recipe, *, rows=None) -> RecipeOutcome` with `StepOutcome` per step.
- `application.recipes.RecipeService`: `save`, `load`, `list`, `run(..., authorize_skip=False) -> RecipeRun`, `dry_run(..., rows=1000) -> RecipeDryRun`; `STEP_VERSION = "recipe/1"`.
- `FileWorkspaceStore.save_recipe`, `load_recipe`, `list_recipes`, `record_recipe_run`, `list_recipe_runs`; state migration 4; `bootstrap.recipe_service`.

## Departures

- `src/dataloaderpp/schemas/__main__.py`: the regenerate command needs a `__main__` module, which the file list missed.
- `src/dataloaderpp/application/transforms/__init__.py`: exports `RECIPE_PREFIX` beside `is_table`.
- The §7.2 example names `normalize_email` (backlog) and `deduplicate_exact` (INT-017), so the test example uses a quarantining cast and `exclude` in their places.
- `move_step` and `add_step` clamp a position past either end instead of raising; undo at the oldest version and redo at the newest leave the current version as it is. No new error codes were needed.
- A step error other than a value failure (for example a missing column) is also reported as `recipe_blocked`, with the step's own code, so the user always learns which step stopped the recipe.
