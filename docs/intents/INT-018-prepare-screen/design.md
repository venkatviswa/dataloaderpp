# INT-018 design

## Problem

Mockup 03 lets a user build a recipe on screen: add, edit, reorder, switch off and undo steps, see what one step changes before saving, and pick a survivor for each duplicate group that conflicts. Recipes so far were files run from the terminal. The screen must never change the source, keep record values out of logs and the recipe file, keep every rule out of the widgets (GUI-01) and say every state in words (GUI-05).

## Options considered

| Option | For | Against |
|---|---|---|
| Preview by running the whole recipe and diffing the end result | One run | Cannot say what the selected step did; later steps hide it |
| Run the enabled steps before the selected one on the sample, then the step, and compare by row number | Shows exactly one step's effect; reuses the recipe engine | Two runs per preview on the 1,000-row sample |
| Survivor picks stored as values | Readable | Puts record values in the recipe file |
| Survivor picks stored as row numbers (lineage) | No value in the file; stable across reruns of the same table | Tied to the table's row numbering |

## Chosen approach

- **Contracts.** Each recipe step gains `enabled` (written only when off, so existing hashes are unchanged; every step off is refused). `DeduplicateExact.keep_rows` holds up to 10,000 hand-picked row numbers. `core/prepare.py` holds `StepDiff`, `DiffRow` and `ConflictGroup`, frozen and bounded (10,000 diff rows, 200 groups).
- **Engine.** `engines/transforms.py` honors picks: in a conflicting group with a pick, the picked row survives and the rest go to quarantine as `duplicate_not_survivor`; groups without a pick follow `on_conflict`. `conflict_groups` lists the groups, their rows and the columns that differ. `engines/recipes.py` skips off steps; `table_before` runs the enabled steps before the selected one on the sample, and `preview_step` runs the step itself (even when off) and builds the `StepDiff` with `engines/prepare.py`, which compares the two tables as text by row number. The scratch folder is emptied afterwards.
- **Service.** `RecipeService.preview_step` and `conflict_groups` open the table through the workspace (scope and checksum checked), work in a scratch folder under `tmp/` and store nothing; logs carry IDs, the recipe hash and counts.
- **Presenter.** `ui/prepare_view.py` (no Qt) holds the steps as a tuple with its own undo and redo, builds the editor form from each step type's fields, and gives the preview text, the groups and the survivor choices. Saving, replaying and exporting go through the recipe service.
- **Page.** `ui/prepare_page.py` draws the mockup's three columns: steps, preview (with the duplicate groups under it) and the step editor. `StepDiffModel` shows ▲ on a changed cell and ⚠ on a value the step left alone.

## Interfaces

- `Recipe.steps[i].enabled: bool = True`; `DeduplicateExact.keep_rows: tuple[int, ...] | None`; `STEP_TYPES: dict[str, type]`.
- `engines.transforms.conflict_groups(source, operation) -> tuple[ConflictGroup, ...]`.
- `engines.recipes.table_before(source, workdir, recipe, step_id, *, rows) -> (Path, int)`; `preview_step(...) -> StepDiff`.
- `engines.prepare.step_columns(operation, before)`; `step_diff(step_id, operation, before, after, *, quarantined, sample_rows, sample_limit) -> StepDiff`.
- `RecipeService.preview_step(workspace, table, recipe, step_id, *, active_client, rows=1000) -> StepDiff`; `conflict_groups(...) -> tuple[ConflictGroup, ...]`.
- `PreparePresenter(tables, recipes)`; `PreparePage(presenter)` with the `message` signal; `DataPage.prepareRequested(action, artifact_id, column)`.

## Risks and how the tests cover them

- A pick drops a row silently: `test_transforms_dedupe_picks.py` checks survivors + quarantined + removed equals the input, and that replaced rows carry `duplicate_not_survivor`.
- Old recipes change hash: `test_core_recipes.py` pins a known hash and checks `enabled` and `keep_rows` are written only when set.
- The preview leaks values or leaves files: `test_recipe_service_preview.py` checks `tmp/` is empty and logs hold no value.
- The screen breaks for keyboard users: the per-skin name and Tab test in `test_prepare_page.py`.
