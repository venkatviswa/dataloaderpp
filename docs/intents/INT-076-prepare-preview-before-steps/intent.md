# INT-076: Prepare preview before any step, with removed spaces shown

- **Release:** 0.4.0 (loader), fixing the 0.2.0 Prepare window
- **SPEC IDs:** PREP-01–06, §3.2, GUI-01
- **ADRs touched:** none
- **Size:** about half a day part-time
- **Status:** done (CI run owed)
- **Mockup:** none
- **Screen:** the Prepare page's preview (mockup 03 as redesigned in INT-059); pictures in `evidence/screenshots/`

## Why

Venkat's Dec 15 hand check of 0.2.0 on his Mac found two things in Prepare:

1. With a table open and no steps, the preview was an empty "No preview yet" box while "Changed only" was ticked. He agreed the preview should show the table's rows ("Yes that's needed. Otherwise it's confusing").
2. Trim spaces on Region reported 132 rows changed, but every before and after cell looked the same ("east" and "east"): the spaces the step removed can't be seen.

## Scope

- `core/prepare.py`: a `TableSample` contract (columns, numbered rows, sample size) that, like `StepDiff`, holds values only to show them.
- `engines/prepare.py`: `table_sample(source, rows=...)` reads the first rows of a table, numbered by lineage row.
- `application/recipes/service.py`: `RecipeService.sample_table(...)` reads the sample under the workspace lock; it stores nothing and logs only the row count.
- `ui/prepare_view.py`: with a table and no steps, the preview shows the sample (title "Preview: the table before any step", one column per table column, no counts); "Changed only" has nothing to filter then (`changed_only_available()`). When a changed cell's before and after differ only in spaces, both show them: `·` for a space and `→` for a tab, with a note under the counts.
- `ui/prepare_page.py`: "Changed only" is off and greyed while there is nothing to compare; the whitespace note shows when a row is marked.
- `scripts/ui_screenshots.py`: Prepare scenes for no steps and for a trim.

## Out of scope

- Showing spaces in the raw sample before any step (values keep their own look; only a change that is spaces alone is marked).
- Any change to what a step does.

## Constraints

- No new library. Synthetic data only. No Salesforce call.
- Values never reach logs (STO, redaction tests unchanged). Tests that must not change: `tests/security/`.

## Decisions made before starting

- Venkat: "Yes that's needed. Otherwise it's confusing" (Dec 15, 21:30Z), on both findings.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/prepare.py
- src/dataloaderpp/engines/prepare.py
- src/dataloaderpp/application/recipes/service.py
- src/dataloaderpp/ui/prepare_view.py
- src/dataloaderpp/ui/prepare_page.py
- scripts/ui_screenshots.py
- tests/unit/test_core_prepare.py
- tests/unit/test_recipe_service_preview.py
- tests/unit/test_ui_prepare_view.py
- tests/gui/test_prepare_page.py

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_core_prepare.py | a sample needs one cell per column | no `TableSample` |
| tests/unit/test_recipe_service_preview.py | the service reads the first rows, numbered, and stores nothing | no `sample_table` |
| tests/unit/test_ui_prepare_view.py | no steps shows the table's rows and turns off Changed only; a trim marks the removed spaces in before and after; a case change is not marked | the preview is empty; spaces are invisible |
| tests/gui/test_prepare_page.py | the preview table has rows with no steps and Changed only is greyed; the space note shows after a trim | an empty table |

## Done when

- [x] A table with no steps shows its rows in the preview
- [x] A change that is only spaces is visible in the preview
- [x] Full gate green (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
