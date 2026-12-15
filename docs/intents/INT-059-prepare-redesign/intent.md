# INT-059: Prepare redesign

- **Release:** 0.3.0 (visual standard, fourth slice)
- **SPEC IDs:** PREP-01–06, GUI-01, GUI-02, GUI-05
- **ADRs touched:** none
- **Size:** about half a day; the page is re-laid and the step list and preview are repainted
- **Status:** done (local checks; CI run owed)
- **Mockup:** reviews/2026-12-15-visual-redesign/04-Prepare (the Dec 15 concept, the visual standard over mockup 03)

## Why

Venkat accepted the Data Explorer in the new look on Dec 15, 2026 ("This new data explorer rocks. Let's do the next ones"). Prepare is next in the BACKLOG's order, after Home (INT-057) and the Environment Manager (INT-058).

## Scope

- `ui/prepare_view.py` (no Qt): `StepRow` gains the step's summary without its number or "(off)", for the card to draw beside the number. `PreviewRow` gains which "after" cells changed and which are flagged, so the preview can tint them.
- `ui/skins.py`: the tinted warning card (the duplicate groups) and the tinted changed cell, both with text kept at the skin's contrast and both in the contrast pairs; side panes drawn as plain columns with one dividing line.
- `ui/prepare_page.py`, laid out as the concept:
  - A page title row: the Prepare mark and title, the table and the recipe pickers under the title, and Undo, Redo, Import…, Export… and Save recipe (the one primary action, with its icon) on the right.
  - Applied steps: the heading with Move up and Move down as icon buttons, the recipe name, the steps as cards (a number badge, the summary, a warning line when the step waits for a survivor, and a status mark at the right: on, off or waiting, which switches the step on and off when clicked, as the box did), then + Add step and Replay all.
  - Preview: the heading with Changed only, the counts under it, the table with each changed "after" cell tinted (the ▲ stays, so color is not the only sign), and the duplicate groups as a tinted warning card with its icon.
  - The step editor: labels above their fields; a value map or condition row can be removed with its own trash button; Apply (primary) and Cancel, with Delete step as a quiet action.
- `ui/shell.py`: the page gets the skin's colors when the skin changes.
- `ui/prepare_widgets.py` (new): the step card delegate and the preview's tint delegate, which paints the model's cell tint under the text because the stylesheet's item rules would otherwise hide it.
- `scripts/ui_screenshots.py --prepare`: the page over a synthetic accounts table with five steps (trim spaces, blanks to null, map values, dates, exact duplicates) and the value map open, at 1280x800, 1440x900 and 1920x1080 in all four skins.

## Out of scope

- Recipe versions ("Recipe v3", "Save as v4" in the concept): recipes have names, not versions, so the picker shows the name and the button says Save recipe (BACKLOG).
- Dragging steps to reorder them: Move up and Move down stay (BACKLOG).
- A "Review groups" button: the groups are shown in the card itself.
- The other screens in the new look: one intent each after this one.

## Constraints

- No new Python library and no new icon file: every icon used is already bundled.
- Services and the presenter's rules stay; the page shows what `PreparePresenter` holds (GUI-01).
- Synthetic data only.
- Tests that must not change: `tests/gui/test_ui_polish.py`, `tests/gui/test_prepare_page.py`, `tests/unit/test_ui_prepare_view.py` (new tests are added beside them, none is edited).

## Decisions made before starting

- No version numbers are shown that the app does not keep.
- The step's on and off box becomes the status mark at the card's right; Space still switches it from the keyboard.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/prepare_view.py
- src/dataloaderpp/ui/prepare_page.py
- src/dataloaderpp/ui/prepare_widgets.py
- src/dataloaderpp/ui/skins.py
- src/dataloaderpp/ui/shell.py
- scripts/ui_screenshots.py
- tests/unit/test_ui_prepare_cards.py
- tests/gui/test_prepare_redesign.py

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_ui_prepare_cards.py | the step summary without its number or "(off)"; changed and flagged cell positions in a preview row; warning-card and changed-cell colors keep contrast in every skin | fields and functions missing |
| tests/gui/test_prepare_redesign.py | the title row holds the mark, title, pickers, Undo, Redo, Import, Export and Save; steps are drawn as cards and a click on the status mark switches a step off and on; a waiting step is taller; changed cells carry a tint; editor labels sit above fields; a map row is removed with its trash button; the groups card has its icon; the panes are plain columns; colors follow the skin | page parts missing |

## Done when

- [x] Prepare matches the concept's layout over a synthetic table
- [x] Screenshots at 1280x800, 1440x900 and 1920x1080 in Standard, Dark, High contrast and Glass in `evidence/screenshots/`
- [x] Every skin passes its contrast tests
- [x] Full gate green apart from the offline dependency audit (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/`
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
