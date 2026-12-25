# INT-018: Prepare screen

- **Release:** 0.2.0 (offline studio)
- **SPEC IDs:** PREP-01–06, PREP-04 (survivor review), GUI-01, GUI-03, GUI-05
- **ADRs touched:** none
- **Size:** two to three days part-time, one commit for the code, one for the docs
- **Status:** done
- **Mockup:** docs/diagrams/mockups/03-prepare.md (approved by Venkat on Dec 14 as drawn)

## Why

Venkat approved mockup 03 on Dec 14 ("Good with mockups 02 and 03 too"). Today a recipe can be written as a file and run from the terminal only. This intent lets him build one on screen: add, edit, reorder, switch off and undo steps, see what each step changes before saving, pick survivors for duplicate groups that conflict, then save, replay or export the recipe.

## Scope

- `src/dataloaderpp/core/recipes.py`: each step gains `enabled` (default on, written to the file only when off, so the hash of every existing recipe stays the same); a recipe with every step off is refused.
- `src/dataloaderpp/core/transforms.py`: `DeduplicateExact.keep_rows`, the row numbers (lineage) picked by hand as survivors. A conflicting group with one picked row keeps it and sets aside the rows that differ from it, whatever `on_conflict` says; groups without a pick follow `on_conflict`. Row numbers, never values, so the recipe file holds no record value for it.
- `src/dataloaderpp/engines/transforms.py`: honors `keep_rows`; `conflict_groups(source, operation)` lists conflicting groups (group row, member rows, the columns that differ), at most 200 groups.
- `src/dataloaderpp/engines/recipes.py`: skips steps that are off; `preview_step(source, workdir, recipe, step_id, rows)` runs the steps before the chosen one and the step itself on the sample and returns the table before and after it.
- `src/dataloaderpp/core/prepare.py` (new): `StepDiff` (the changed rows by row number with the before and after text of the step's columns, changed-row and error counts, rows removed and set aside) and `ConflictGroup`.
- `src/dataloaderpp/engines/prepare.py` (new, Polars): compares the two tables by row number and builds the `StepDiff`.
- `src/dataloaderpp/application/recipes/service.py`: `preview_step(...)` and `conflict_groups(...)` on the dry-run sample (first 1,000 rows by default), storing nothing; logs IDs and counts only.
- `src/dataloaderpp/ui/prepare_view.py` (new, no Qt): `PreparePresenter`. Table and recipe choice, the step list with on/off, move, undo and redo through `RecipeHistory`, the Add step menu in the mockup's four groups (text, columns, rows, values), a field form for every step type built from the step's own model (text, column list, choice, number, yes/no, value map), the preview text ("312 rows changed", "0 errors", Changed only), the duplicate groups with a survivor choice per group, Save recipe, Replay all (a full run storing a new table) and Export recipe (the recipe's JSON to a file the user picks).
- `src/dataloaderpp/ui/prepare_page.py` (new, Qt): the Prepare page from mockup 03: steps panel, preview table with ▲ for a changed cell and ⚠ for a value the step left alone, duplicate groups panel, step editor; a `QAbstractTableModel` for the preview (`StepDiffModel`).
- `src/dataloaderpp/ui/data_view.py`, `src/dataloaderpp/ui/data_page.py`: Open in Prepare, Add fix step and Exclude column work (they open Prepare with the table, add a step for the selected column, or add an exclude step).
- `src/dataloaderpp/ui/shell.py`, `src/dataloaderpp/ui/app.py`, `src/dataloaderpp/bootstrap.py`: the Prepare page replaces its placeholder; the app hands it the recipe service.
- `tests/gui/harness/services.py`: the fake services gain the recipe service.

## Out of scope

- Keeping every saved version of a recipe: the store keeps one file per recipe, so Save replaces it and the button reads "Save recipe", not "Save as v4". Backlog.
- Joins (PREP-07) and fuzzy duplicates (PREP-08): V1.
- Running a recipe on a connected org's data: 0.3.0 onward.

## Constraints

- No new library.
- The preview never writes restricted bytes outside the workspace `tmp/`, which is emptied after each preview; no value goes to a log line, an error or `preferences.toml`.
- Existing recipe files and their hashes stay valid (`enabled` and `keep_rows` are written only when set).
- Words, never color alone (GUI-05): changed cells carry ▲, untouched cells ⚠, off steps say "off".
- Tests that must not change: all existing tests. Assertions that may change, and why: `tests/gui/test_shell.py`'s rail test reads the Prepare placeholder note, which goes; `tests/gui/test_data_page.py` checks the Prepare actions are disabled, which they no longer are.

## Decisions made before starting

- Mockup 03 approved as drawn (Venkat, Dec 14), with the departures above (Save recipe, one file per recipe).
- Step on/off lives in the recipe so a saved recipe keeps its off steps; off steps never run.
- Manual survivors are row numbers so the recipe holds no record value for them; the rows they replace go to quarantine as `duplicate_not_survivor`, never dropped silently (PREP-04).
- The preview runs on the dry-run sample (first 1,000 rows); the counts say so.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/recipes.py
- src/dataloaderpp/core/transforms.py
- src/dataloaderpp/core/prepare.py
- src/dataloaderpp/engines/transforms.py
- src/dataloaderpp/engines/recipes.py
- src/dataloaderpp/engines/prepare.py
- src/dataloaderpp/application/recipes/service.py
- src/dataloaderpp/ui/prepare_view.py
- src/dataloaderpp/ui/prepare_page.py
- src/dataloaderpp/ui/data_view.py
- src/dataloaderpp/ui/data_page.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/app.py
- tests/unit/test_core_recipes.py
- tests/unit/test_core_prepare.py
- tests/unit/test_transforms_dedupe_picks.py
- tests/unit/test_recipe_engine_prepare.py
- tests/unit/test_recipe_service_preview.py
- tests/unit/test_ui_prepare_view.py
- tests/unit/test_ui_data_view.py
- tests/gui/test_prepare_page.py
- tests/gui/test_data_page.py
- tests/gui/harness/services.py
- src/dataloaderpp/schemas/recipe.schema.json

## Departures

- `bootstrap.py`, `application/recipes/__init__.py` and `tests/gui/test_shell.py` did not change: the app already had the recipe service through `offline_services`, and the shell keeps the placeholder when no Prepare presenter is given, so the rail test still holds.
- `schemas/recipe.schema.json` regenerated for `enabled` and `keep_rows`.
- Steps move with Move up and Move down buttons instead of dragging, so the order can be changed by keyboard and checked in tests.
- The presenter keeps its own undo and redo history of the step list instead of `RecipeHistory`, because a recipe on screen can have no steps yet, which a `Recipe` refuses.
- Add fix step adds a trim step on the selected column; Exclude column adds its step at once, so its button loses the ellipsis.
- `null_columns` and `exclude_from_payload` are left out of the Add step menu; they belong to the privacy studio (0.6.0 since the Dec 25 release order) and still run from a recipe file.
- A recipe with every step off is refused, so a duplicate step whose groups still need a survivor stays on, with its warning, when it is the only step; with other steps on it starts off until every group has a survivor.
- The preview's counts read "N rows changed", "N errors", "N left alone" and, when the step removes rows, "N removed".
- `DiffRow.kept` added, so a row a step removes or sets aside shows as such.
- Re-import from the Data page stays disabled with a new reason (`REIMPORT_REASON`); the null and blank labels moved to `ui/data_view.py`, shared by both pages.
- The engine's survivor picks use the internal column names `__dlpp_pick`, `__dlpp_picked` and `__dlpp_variant:<n>`; the whole `__dlpp_` prefix was reserved in the Dec 14 review fix (382c47d).

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_core_recipes.py | `enabled` defaults on and is written only when off; old hashes unchanged; all steps off refused | `enabled` unknown field |
| tests/unit/test_core_prepare.py | StepDiff and ConflictGroup contracts frozen, counts not negative | `dataloaderpp.core.prepare` missing |
| tests/unit/test_transforms_dedupe_picks.py | a picked row survives a conflicting group, the rest go to quarantine; unpicked groups follow `on_conflict`; a pick outside any group is ignored; block passes when every group is picked; `conflict_groups` lists groups and differing columns | `keep_rows` unknown; `conflict_groups` missing |
| tests/unit/test_recipe_engine_prepare.py | off steps skipped; preview_step before and after; the diff marks changed and untouched cells, removed and set-aside rows | `preview_step` missing |
| tests/unit/test_recipe_service_preview.py | preview and conflict groups through the workspace, nothing stored, `tmp/` empty after, logs hold no value | methods missing |
| tests/unit/test_ui_prepare_view.py | step list text with off steps; add, edit, move, switch off, undo, redo; field forms for every step type; preview text; survivor picks enable the step; save, replay, export | `dataloaderpp.ui.prepare_view` missing |
| tests/gui/test_prepare_page.py | the page matches the mockup; a step edited and applied; Changed only; a survivor picked; the preview model passes the model tester; named and Tab-reachable under each skin | `dataloaderpp.ui.prepare_page` missing |

## Done when

- [x] The Prepare page matches mockup 03 with the departures above, under each skin
- [x] Steps can be added, edited, reordered, switched off, undone and redone; the preview shows what the selected step changes on the sample
- [x] Conflicting duplicate groups can each get a survivor; the rows replaced go to quarantine, never dropped silently
- [x] Save, Replay all and Export recipe work; existing recipe files and hashes stay valid
- [x] Open in Prepare, Add fix step and Exclude column work from the Data page
- [x] Words, never color alone; every widget named and reachable by Tab under each skin
- [x] Full gate green (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit

Closed on local checks. Owed: the Linux, Windows and macOS CI run (GitHub Actions is stopped, `docs/delivery/ci-owed.md`) and Venkat's hand check of the real window under each skin.

## Addition: Import recipe (Dec 14)

Venkat approved on Dec 14 ("Yes, add Import"), recorded here as scope added to INT-018 rather than a new intent. Code commit 28088f3.

- An Import… button beside the recipe choice reads a `.json` recipe file of at most 1 MB, the same limit and parser (`parse_recipe`) as `dlpp validate`. Nothing in the file is run and no network call is made.
- A file that is not a usable recipe (not JSON, not an object, an unknown step, a reserved column name, too large) is refused with the parser's message; no value from the file is echoed and nothing is saved.
- A valid recipe is saved in the workspace's recipes and opened in the editor, ready to preview and replay.
- Importing the same recipe again opens the saved one. A different recipe with the same name is saved beside it as "<name> (imported)", then "(imported 2)" and so on.
- Tests: `tests/unit/test_ui_prepare_view.py` (import, no workspace, five bad files, re-import, same name) and `tests/gui/test_prepare_page.py` (`test_import_recipe_loads_a_shared_file`). Red run: 10 failed, 27 passed before the code. Full gate after: 10 of 11 (the dependency audit cannot reach api.osv.dev), 3,495 passed, 2 skipped.
- Files: `src/dataloaderpp/ui/prepare_view.py`, `src/dataloaderpp/ui/prepare_page.py`, the two test files, and the screenshots in `evidence/screenshots/`.
