# INT-091: Filter builder

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** PREP-03, PREP-06, GUI-01
- **ADRs touched:** none
- **Size:** about a day
- **Status:** done
- **Mockup:** Prepare review (Dec 16) page of the mockup canvas, board 17; approved Dec 16

## Why

Venkat, Dec 16 (18:23Z): "make the filters/ transforms more intuitive". At 18:42Z: "Build all three". Today Filter rows is a table of free-text cells with tests such as `not_matches`, and no way to see how many rows each condition catches.

## Scope

- `core/transforms.py`: new condition tests is blank, is not blank, contains, doesn't contain, starts with, ends with and is one of (a comma-separated list, each value trimmed); `FilterRows.ignore_case` (off by default). Blank means null or only spaces.
- `engines/transforms.py`: one public function builds a condition's test, used by the filter and by the preview counts.
- `core/prepare.py` and `engines/recipes.py`: a filter step's preview carries how many sample rows each condition matches.
- `core/recipes.py` and `schemas/recipe.schema.json` (regenerated) for the new tests and field.
- `ui/prepare_view.py` and `ui/prepare_page.py`: Keep or Remove rows, all or any, one card per condition with a column picker, the test in words and a value box (hidden for blank tests), Ignore case, Add condition, a count per condition and "Keeps X of N sample rows".

## Out of scope

- Comparisons by number or date (greater than, before, between): backlog.
- Nested groups of conditions.

## Constraints

- No new library. A recipe saved with `is_null`, `not_null`, `equals` or `matches` runs the same; the old null tests are offered in the builder only when a loaded step already uses them.
- Messages and saved state hold no data values.
- Tests that must not change: `tests/security/`.

## Decisions made before starting

- "Contains", "starts with", "ends with" and "is one of" compare text literally, not as patterns. "Matches a pattern" stays the regex test.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/transforms.py
- src/dataloaderpp/core/prepare.py
- src/dataloaderpp/core/recipes.py
- src/dataloaderpp/engines/transforms.py
- src/dataloaderpp/engines/recipes.py
- src/dataloaderpp/schemas/recipe.schema.json
- src/dataloaderpp/ui/prepare_view.py
- src/dataloaderpp/ui/prepare_page.py
- src/dataloaderpp/ui/*.py
- tests/unit/*.py
- tests/gui/*.py
- scripts/ui_screenshots.py
- docs/**

## Departures

- None.

## What changed from the plan

- `core/recipes.py` needed no change: the recipe's steps take the filter as it now is.
- Keep or Remove is two radio buttons with a note each, as the other choices with notes are.
- The value box shows a hint for the tests that need one ("Values separated by commas" for is one of).
- The older null tests read "is empty (null only)" and "is not empty (null only)" when a loaded step uses one.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_filter_builder.py | Each new test keeps the right rows; blank counts spaces | Unknown test refused |
| tests/unit/test_filter_builder.py | Ignore case for equals, contains and is one of | Unknown field refused |
| tests/unit/test_filter_builder.py | Preview counts per condition | No counts on the diff |
| tests/unit/test_filter_builder.py | Old recipes with is_null and matches unchanged | Passes before and after |
| tests/gui/test_filter_builder.py | Cards, test words, value hidden for blank, keeps-of count | Free-text table |

## Done when

- [x] Filter rows is built from condition cards in words, with counts per condition
- [x] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
- Each card's Remove button sits under the card, beside its count, so two dropdowns fit side by side in the editor at 1440 px; the first screenshot showed the cards running past the panel's edge.
