# INT-063: Validation redesign

- **Release:** 0.3.0 (visual standard, eighth slice)
- **SPEC IDs:** §9.2, VAL-01 to VAL-08, VAL-11, GUI-01, GUI-02, GUI-04, GUI-05
- **ADRs touched:** none
- **Size:** about half a day; the Validate page is re-laid, the checks and the service stay
- **Status:** done
- **Mockup:** mockup 07 (approved Dec 14) in the Dec 15 visual standard, with the outside review's Validation notes (relayed Dec 15, 04:51Z)

## Why

Venkat accepted the Data Explorer in the new look on Dec 15, 2026 ("This new data explorer rocks. Let's do the next ones"). Validation follows Mapping (INT-062) in the BACKLOG's order. The review he shared scores the Validation mockup 7.5/10: the concept holds, the hierarchy is weak. It asks for four tiles with a count and a share of the rows (ready, warnings, blocked, unknown), a horizontal quality bar under them, an issue navigator on the left, the affected rows in the middle with the offending cells highlighted, and an action bar with Fix in Prepare, Exclude affected rows, Export issues and Continue to load when permitted.

## Scope

- `ui/validation_view.py` (no Qt):
  - each tile carries its share of the checked rows in words ("66.7% of rows");
  - the shares for the quality bar, in the order ready, warning, blocked, unknown;
  - each issue line carries its state in words (Blocked, Warning, Not checked) and its chip tone;
  - the issue detail names the column whose cells hold the offending values, so the page can mark them;
  - a one-line overall verdict for the title row ("4 of 6 rows blocked", "All 6 rows ready locally").
- `ui/grid/bars.py`: a `DistributionBar`, a rounded bar split into tone segments, painted in the skin's colors (QPainter, no library).
- `ui/validation_page.py`:
  - **Title row:** the page mark, Validate, the line saying what is checked against what, and Run checks as the one primary.
  - **Setup card:** table → saved mapping, Look up parent keys in the org, and the line saying when it was checked.
  - **Tiles:** an icon, the count in the tone's color, the caption and the share.
  - **Quality bar** under the tiles, with the rows set aside under it.
  - **Issue navigator (left):** each check on a field as a row with a tone mark, the check's name, the field under it and the row count as a chip.
  - **Affected rows (right):** the heading, the explanation, the rows with the offending cells washed in the issue's tone, Showing N of M, and the action bar Fix in Prepare, Exclude affected rows, Put rows back, Export issue rows.
  - **Footer:** the local-checks note, Export clean rows, and Go to load, which waits for 0.4.0 as before.
  - Everything the page paints itself takes the window's skin.
- `ui/shell.py`: the Validate page gets the window's skin like Map, Prepare and SOQL, and the Context pane steps aside on it as on Map.
- `ui/skins.py`: a count can take its tone's color (`tileTone`), from the chip colors.
- `ui/theme.py`: the quality bar is recolored with the skin.
- `scripts/ui_screenshots.py --validate`: the page after a run over synthetic data, with an issue picked, at three sizes in all four skins.

## Out of scope

- Loading: Go to load stays disabled until 0.4.0, as before.
- New checks, new services or a change to what a run stores.
- Showing more columns of an affected row: the service returns the key and the field's column only, and stays so (rows are never logged or stored).
- The reconciled synthetic dataset across all screens the review suggests: a docs task for the full hand test, not this page.

## Constraints

- No new Python library and no new icon file.
- The service, the checks and the presenter's rules stay (GUI-01); the run stays off the window's thread (GUI-04).
- Synthetic data only; no Salesforce call.
- Tests that must not change: `tests/gui/test_validation_page.py`, `tests/unit/test_validation_view.py`, `tests/gui/test_shell_map_validate.py`.

## Decisions made before starting

- The page keeps its object names, its buttons' words and its signals, so the existing tests and the window drive it as before; "Exclude these rows" became "Exclude affected rows", as the review words it, since no test reads it.
- Go to load is no longer a primary button while it waits for 0.4.0, so Run checks is the page's one primary; the Quick Load page decides how loading starts.
- The offending column is the mapped source column of the issue's field; when the key and the field share a column, that column is marked.
- Unknown rows draw in the neutral tone, so the bar never says a row passed when it was not checked.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/validation_view.py
- src/dataloaderpp/ui/validation_page.py
- src/dataloaderpp/ui/grid/bars.py
- src/dataloaderpp/ui/theme.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/skins.py
- scripts/ui_screenshots.py
- tests/unit/test_ui_validation_summary.py
- tests/gui/test_validation_redesign.py

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_ui_validation_summary.py | tile shares in words and summing to the rows; the bar's shares in order and empty before a run; each issue line's state word and tone; the detail names the offending column; the verdict line for blocked, warning-only, all-ready and no run | attributes and functions missing |
| tests/gui/test_validation_redesign.py | the title row with the mark and Run checks as the one primary; tiles with icons, counts and shares; the quality bar's shares after a run; navigator rows with tone and count; the offending cells washed and the others not; Exclude affected rows; the page and its bar repaint when the skin changes; the window passes its skin to the page | widgets and attributes missing |

## Done when

- [x] The Validate page matches the layout over synthetic data
- [x] Screenshots in Standard, Dark, High contrast and Glass in `evidence/screenshots/`
- [x] Every skin passes its contrast tests
- [x] Full gate green apart from the offline dependency audit (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/`
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
