# INT-018 gate run

Cloud workspace, Linux x86_64, CPython 3.14.6, Polars and DuckDB from the lockfile, PySide6 6.12.1 offscreen, Dec 14, 2026, on the tree committed as 7321335. `bash scripts/check.sh`: 10 of 11 gates passed. Tests: 3,252 passed, 2 skipped. Core branch coverage 99%. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy). mypy strict and the seven import contracts pass; the secret scan over 38001b9..HEAD finds nothing; the scope check flagged `schemas/recipe.schema.json`, now listed in the intent's files and departures.

GitHub Actions is stopped, so the Linux, Windows and macOS gate jobs are owed (`docs/delivery/ci-owed.md`). A hand check on the real window is Venkat's.

## Done-when checks

- The page matches mockup 03 with the departures, under each skin: `test_the_page_has_the_mockup_regions`, screenshots.
- Add, edit, reorder, off, undo, redo, preview: `test_a_step_is_added_edited_applied_and_previewed`, `test_switching_off_and_undo`, the presenter tests in `test_ui_prepare_view.py`, `test_recipe_engine_prepare.py`.
- Survivors per conflicting group, replaced rows to quarantine: `test_a_survivor_is_picked_for_each_duplicate_group`, `test_transforms_dedupe_picks.py`.
- Save, Replay all, Export; old files and hashes valid: `test_save_replay_and_export`, `test_core_recipes.py`.
- Open in Prepare, Add fix step, Exclude column: `test_open_in_prepare_from_the_data_page`, the Data page signal test.
- Words, never color alone; named and Tab-reachable under each skin: ▲ and ⚠ in `test_step_diff_model_passes_the_model_tester`, `test_the_prepare_page_is_named_and_reachable_by_tab_under_each_skin`.
- Red run: `red-run.md`.

## Review (docs/REVIEW.md, three passes)

No Important findings left open. Fixed before the close:

- [Bugs] Previewing a step that is off when every other step is off would have built a recipe with no step on, which the model refuses; the preview now forces the previewed step on.
- [Spec] A recipe with every step off is refused (no silent no-op recipe); a lone duplicate step waiting for survivors stays on with its warning.

Nits:

- [Security] Previews read the table through the workspace service, work in a scratch folder under `tmp/` that is emptied afterwards, and log IDs, the recipe hash and counts only (`test_recipe_service_preview.py`). Survivor picks are row numbers, so the recipe file holds no record value.
- [Spec] At 1,440 pixels the preview column is narrow beside the steps and editor; the splitter between the columns can be dragged, but its sizes are not saved yet. Worth a look in Venkat's hand check.
- [Spec] The engine uses internal `__dlpp_` column names for picks; the reserved-prefix fix from the outside review comes next.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
