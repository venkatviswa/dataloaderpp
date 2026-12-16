# INT-063 gate run

Code in one commit: cd1718d. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 15, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 5,102 passed, 2 skipped, 5 deselected (27 more than the INT-062 run). mypy strict, ruff, import contracts, core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run (stopped since Dec 13); INT-063 is listed in docs/delivery/ci-owed.md.

No new Python library, font or icon file; the tile icons are Lucide SVGs already bundled, and the quality bar is painted with QPainter. No Salesforce call. The checks, their results and the exports don't change.

Owed by Venkat: his look at the Validate page from `screenshots/` and a run on his Mac.

## Done when

- The page: `tests/gui/test_validation_redesign.py` (mark and Run checks as the one primary; tile icons and shares; the quality bar hidden before a run and split by state after; navigator rows with tone, field and count; only the offending cells washed; Exclude affected rows; the repaint in a new skin; the window passing its skin and the Context pane stepping aside on Validate).
- The rules without Qt: `tests/unit/test_ui_validation_summary.py` (share words never 0% or 100% unless exact, tile chips, the bar's segments, an issue's state, tone and count, the column with the offending values, the verdict by the worst state).
- Older tests unchanged: `test_validation_page.py`, `test_validation_view.py`, `test_shell_map_validate.py`.
- Screenshots: `screenshots/` (12 PNGs). Red run: `red-run.md`.

## Review (docs/REVIEW.md, three passes)

No Important findings. Found while closing and fixed:

- [Correctness] The stylesheet's item rule painted over the cells' background, so the offending values showed no wash; a small delegate paints the brush and the text color.
- [Quality] The Context pane stayed open on Validate and squeezed the rows; Validate now joins the focused pages, as Map does.

Known gaps: the wash marks the whole column's offending cells for the picked check, not each cell's own reason when two checks hit one cell; Go to load waits for the Quick Load page (INT-044).

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
