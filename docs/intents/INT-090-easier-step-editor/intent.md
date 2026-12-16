# INT-090: Easier step editor

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** PREP-01, PREP-02, PREP-03, PREP-04, PREP-05, PREP-06, GUI-01, GUI-05
- **ADRs touched:** none
- **Size:** about a day
- **Status:** done
- **Mockup:** Prepare review (Dec 16) page of the mockup canvas, boards 15 and 16; approved Dec 16

## Why

Venkat, Dec 16 (18:23Z): "can we review prepare screen and make the filters/ transforms more intuitive". At 18:42Z he approved the mockups: "Build all three". Today a step's form asks for column names typed with commas, shows option codes such as `quarantine`, shows settings that don't apply, and only previews a step once it is applied.

## Scope

- `ui/prepare_view.py` (presenter, Qt-free):
  - The columns a step can pick are the ones that exist at that step: the source table's columns, changed by the earlier steps that rename, split, concatenate, copy or exclude columns.
  - Options in plain words: what to do when a value can't be converted (Stop and show me, Set those rows aside, Drop those rows), all or any, case, nulls, cast target, which duplicate to keep, and what to do on a name clash.
  - Settings that don't apply are hidden: a cast's decimal places unless the target is a decimal, its true and false words unless the target is true-false; map values' error choice unless unmapped values are errors; deduplicate's order column unless it keeps the latest or earliest.
  - A live preview of the step being edited, before Apply: "Preview of step N, not applied yet", or "Finish the step's settings to see the preview" while the form can't be read yet.
  - Delete step only when editing a saved step; the Apply button reads Add step for a new one.
  - Each Add step entry has a one-line description, and the menu can be searched.
  - Suggested steps for a column, for the preview's right-click menu.
  - Replay all asks before a recipe whose step drops rows runs, and only then gives the run permission to drop them.
- `ui/prepare_page.py`: a checkable column list in click order for multi-column settings, with the picked names under it; a fixed column picker for one column; radio buttons with a one-line note for the error choice; the form previews as it is changed (a short delay while typing); the Add step menu with sections, descriptions and a search box; right-click on a preview column header offers the suggested steps.

## Out of scope

- The filter builder (INT-091) and email checks (INT-092).
- Showing a column's data type next to its name: shown only if the preview already carries it.
- Any change to what a step does when it runs.

## Constraints

- No new library. The presenter stays Qt-free.
- A recipe saved before this intent loads and runs the same.
- "Drop those rows" still asks for the run's skip permission (`authorize_skip`), as today.
- Tests that must not change: `tests/security/`.

## Decisions made before starting

- Cast targets stay text, whole number, decimal number and true-false; the mockup's Date entry is the existing Parse date step.
- A column a step names that no longer exists at that step stays listed, so an old recipe's step still opens.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/prepare_view.py
- src/dataloaderpp/ui/prepare_page.py
- src/dataloaderpp/ui/*.py
- tests/unit/test_ui_prepare_*.py
- tests/gui/test_prepare_*.py
- scripts/ui_screenshots.py
- docs/**

## Departures

- `tests/gui/test_continue_to_map.py`: it typed a step's column into the old comma box; it now ticks it in the column list. What it checks is unchanged.
- `tests/gui/test_steps_lead_on.py`: the same change, a column ticked in the list in place of typed. What it checks is unchanged.

## What changed from the plan

- "Drop those rows" in the approved mockup carried a confirm, and Replay all in the window had no way to give the run permission to drop rows, so it refused such a recipe. Replay all now asks first ("Drop rows?") and passes the permission only on Yes.
- The error choice sits last in each form, after what the step does, as the mockup draws it, and the cast's type is labelled "Change it to".
- Column types aren't shown beside names: the preview doesn't carry them yet.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_ui_prepare_editor.py | Columns offered at a step follow earlier renames and excludes | Only the source columns are offered |
| tests/unit/test_ui_prepare_editor.py | Error choice shown in words with notes | Codes `block`, `quarantine`, `skip` |
| tests/unit/test_ui_prepare_editor.py | Cast hides decimal places unless decimal | Field always shown |
| tests/unit/test_ui_prepare_editor.py | Draft previews before Apply, with the not-applied title | Preview only after Apply |
| tests/unit/test_ui_prepare_editor.py | Delete only when editing; Add step label for a new step | Delete shown for a new step |
| tests/gui/test_prepare_editor.py | Column list keeps click order; Add step menu search hides entries | No list, no search |

## Done when

- [x] Every step form picks columns from a list and shows options in words, with fields that don't apply hidden
- [x] Editing a step previews it before Apply
- [x] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
