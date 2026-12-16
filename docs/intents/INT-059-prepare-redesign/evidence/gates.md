# INT-059 gate run

Code in one commit: 7321ee3. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 15, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 4,967 passed, 2 skipped, 5 deselected (24 more than the INT-058 run). mypy strict, ruff, import contracts (7 kept), core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run (stopped since Dec 13); INT-059 is listed in docs/delivery/ci-owed.md.

No new Python library, font or icon file. No Salesforce call; the screenshots use a synthetic accounts table.

Owed by Venkat: his look at Prepare, from `screenshots/` and a run on his Mac.

## Done when

- The concept's layout: `tests/gui/test_prepare_redesign.py` (title row with Save recipe as the only primary, plain panes, step cards with a status mark that switches the step on a click and only selects elsewhere, Space, a taller waiting step with its tooltip, tinted changed and flagged cells, labels above fields, a map row removed by its trash button, the groups card icon, Delete step quiet, Move up and Move down as icon buttons, the skin from the window and on a change).
- Every skin's contrast: `tests/unit/test_ui_prepare_cards.py` (the warning card and the changed cell keep the text's contrast in all four skins and are in the contrast pairs) and `tests/unit/test_ui_skins.py`.
- Older tests unchanged: `test_prepare_page.py`, `test_ui_prepare_view.py`, `test_ui_polish.py`.
- Screenshots: `screenshots/` (12 PNGs). Red run: `red-run.md`.

## Review (docs/REVIEW.md, three passes)

No Important findings. Found while closing and fixed:

- [Correctness] The stylesheet's item rules hid the model's cell tint, so the preview showed no color; a tint delegate now paints it under the text.
- [Quality] The rows' trash buttons were taller than the rows and drew in the neutral first-draw color until the skin was applied again; they now fit the row and take the skin's colors when the editor is rebuilt or a row is added.
- [Correctness] In High contrast the warning tint matched the panel (black on black); it uses the skin's warning background there.

Known gaps, in BACKLOG: recipe versions, dragging a step card, the Context pane on Prepare (narrow preview at 1280 px, and it says "No workspace selected" while one is open).

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
