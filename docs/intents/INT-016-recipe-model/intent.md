# INT-016: Recipe model

- **Release:** 0.2.0 (offline-studio)
- **SPEC IDs:** PREP-06 (applied steps, edit and reorder, undo and redo, replay), §7.2 recipe model, §5.3 `recipes/`, CLI-09, CLI-15 (published JSON Schema), AC-02
- **ADRs touched:** none
- **Size:** two days part-time, one commit for the code, one for the docs
- **Status:** in progress
- **Mockup:** none

## Why

A recipe is the list of cleaning steps, kept as a file you can read, edit, put under version control and run again on next month's extract. Running it leaves one new table with its provenance and leaves the input unchanged (AC-02).

## Scope

- `core/recipes.py`: `Step` (a slug `id` plus one INT-015 operation, written flat in the file as in §7.2), `Recipe` (`schema_version: 1`, slug `recipe_id`, `name`, optional `description`, 1 to 200 steps with unique IDs), `recipe_sha256` over canonical JSON, `parse_recipe(text)` (JSON only, at most 1 MiB), `recipe_json_schema()`. Editing as pure functions that return a new recipe: `add_step`, `remove_step`, `move_step`, `replace_step`. `RecipeHistory` for undo and redo (at most 100 versions). Errors without values: `recipe_too_large`, `recipe_step_not_found`, `recipe_step_exists`, `recipe_not_found`, `recipe_blocked` (step position, the step's own error code, the count). The `RecipeStore` port.
- `src/dataloaderpp/schemas/recipe.schema.json`: the published JSON Schema, generated from the model; a test fails when it is out of date (CLI-15).
- `engines/recipes.py`: `apply_recipe(source, workdir, recipe, *, rows=None) -> RecipeOutcome`, running each step with the INT-015 engine in a scratch folder: the final table, one result per step and the quarantine file of each step that had one. `rows` limits the input to its first rows for a dry run.
- `infrastructure/workspace/store.py`: recipes saved as `recipes/<recipe_id>.json` in the workspace (§5.3), listed and loaded back through `parse_recipe`; state migration 4 adds `recipe_runs` (output and input artifact IDs, recipe hash, step count, row counts, time; no recipe ID, step ID or value).
- `application/recipes/`: `RecipeService.save`, `load`, `list`, `run(workspace_id, table_id, recipe, *, authorize_skip=False)` and `dry_run(..., rows=1000)`. `run` stores one `DERIVED_RESTRICTED` table artifact (parent = input, step version `recipe/1`) and one quarantine artifact per step that quarantined rows (parent = the new table); nothing is stored when a step blocks. `dry_run` stores nothing and labels its counts with the sample size. A recipe with any `skip` step needs `authorize_skip=True` before any work.
- Tables made by a recipe can be transformed, profiled and fed to another recipe.
- `bootstrap.recipe_service`, exit codes for the new errors.

## Out of scope

- YAML recipe files: reading YAML at run time needs PyYAML as an app dependency (today it is a dev tool only), which is Venkat's call; JSON files now.
- CLI commands (`dlpp recipe run`, `dlpp validate`): INT-019. Prepare screen, preview diff and undo buttons: INT-018.
- Invalidating previews, privacy approvals and plans when a step changes (§7.2): those objects do not exist yet; the stored recipe hash is what later intents compare.
- Exact duplicate steps: INT-017 adds `deduplicate_exact` to the same step list.

## Constraints

- Recipes are data, not code (CLI-09): JSON parsed by the standard library, no includes, no paths, no expressions run; unknown fields refused.
- No new libraries.
- A recipe holds operation parameters that can be record values (fill values, maps), so it stays in the workspace; state and logs get the recipe hash and counts only.
- Step and recipe IDs are slugs (`^[a-z0-9][a-z0-9-]{0,63}$`), so a file name built from a recipe ID cannot leave `recipes/`.
- Tests that must not change: all existing.

## Decisions made before starting

- One artifact per run, as §7.2 says ("a new immutable artifact"); per-step tables live only in the scratch folder during the run.
- A blocked step stops the run at that step; earlier steps are not stored.
- History keeps whole recipe versions (small files), not diffs.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/recipes.py
- src/dataloaderpp/schemas/__init__.py
- src/dataloaderpp/schemas/recipe.schema.json
- src/dataloaderpp/engines/recipes.py
- src/dataloaderpp/application/recipes/__init__.py
- src/dataloaderpp/application/recipes/service.py
- src/dataloaderpp/application/transforms/service.py
- src/dataloaderpp/infrastructure/workspace/state_migrations.py
- src/dataloaderpp/infrastructure/workspace/store.py
- src/dataloaderpp/bootstrap.py
- src/dataloaderpp/cli/exit_codes.py
- tests/unit/test_core_recipes.py
- tests/unit/test_recipe_schema.py
- tests/unit/test_recipes_engine.py
- tests/unit/test_recipe_service.py
- tests/unit/test_cli_exit_codes.py
- tests/security/test_recipe_state_has_no_values.py
- BUILD_STATUS.md

## Departures

- src/dataloaderpp/schemas/__main__.py: the regenerate command (`python -m dataloaderpp.schemas`) needs it.
- src/dataloaderpp/application/transforms/__init__.py: exports `RECIPE_PREFIX` beside `is_table`.
- BUILD_STATUS.md did not change in the code commit.
- Positions past either end are clamped and undo or redo at an end changes nothing, so no extra error codes were needed; a non-value step error is also reported as `recipe_blocked` with the step's own code (design.md).

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_core_recipes.py | The §7.2 example (without the INT-017 step) parses; flat step format round-trips; duplicate step IDs, bad slugs, unknown fields, too large refused; add, remove, move, replace; undo and redo; hash stable across key order | ModuleNotFoundError: dataloaderpp.core.recipes |
| tests/unit/test_recipe_schema.py | Published schema equals the generated one; it validates the example's shape | FileNotFoundError or ModuleNotFoundError |
| tests/unit/test_recipes_engine.py | Steps run in order; per-step results; quarantines per step; block names the step; first-rows dry run | ModuleNotFoundError: dataloaderpp.engines.recipes |
| tests/unit/test_recipe_service.py | Save, list, load; run stores one table and its quarantines with parents; input unchanged; same recipe twice gives the same table bytes; block stores nothing; skip needs authorization; dry run stores nothing; recipe output can be profiled and transformed | ModuleNotFoundError: dataloaderpp.application.recipes |
| tests/security/test_recipe_state_has_no_values.py | Planted values in a recipe absent from state and logs | ModuleNotFoundError |

## Done when

- [x] A recipe of every INT-015 operation type runs end to end through the service, and running it twice gives byte-identical table artifacts.
- [x] The published schema is generated from the model and checked by a test.
- [x] Full gate green (`bash scripts/check.sh`) and CI green on Windows and macOS.
