# INT-062 gate run

Code in one commit: eb23f5d. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 15, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 5,075 passed, 2 skipped, 5 deselected (63 more than the INT-061 run). mypy strict, ruff, import contracts, core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run (stopped since Dec 13); INT-062 is listed in docs/delivery/ci-owed.md.

No new Python library, font or icon file; the arrows are painted with QPainter. No Salesforce call. The mapping file format doesn't change.

Owed by Venkat: his look at the Map page from `screenshots/` and a run on his Mac, above all dragging with a real mouse and trackpad.

## Done when

- The layout: `tests/gui/test_mapping_redesign.py` (title row with one primary; target card on one line; grid headers and status chips; summary line; inspector per row; Not mapped muted; the Context pane steps aside on Map; a picked row survives a refresh).
- The Connect view: `tests/gui/test_mapping_connect.py` (Connect first, Grid second; a mouse drag from a column to a field links them; a second field for the same column; a drop off the fields or a plain click links nothing; searches on both sides with the hidden links counted; an arrow picked by a click and removed by Delete or Remove link; Link and double-click; a drop on a taken field moves it; a second grid row's link in the inspector; arrow colors from the skin).
- The rules without Qt: `tests/unit/test_ui_mapping_status.py` (statuses, tones, confidence words, summary, inspector, the warning chip's contrast) and `tests/unit/test_ui_mapping_links.py` (one column to several fields, one column per field, unlink, per-row edits, every link kept on open and import).
- Older tests unchanged: `test_mapping_page.py`, `test_mapping_view.py`, `test_shell_map_validate.py`, `test_ui_polish.py`.
- Screenshots: `screenshots/` (20 PNGs). Red run: `red-run.md`.

## Review (docs/REVIEW.md, three passes)

No Important findings. Found while closing and fixed:

- [Correctness] Opening a saved mapping or an import kept only the last field of a column that fills two; every link is kept now.
- [Correctness] High contrast's warning color is the text color on black, so a Review chip vanished; the chip takes the warning tint.
- [Quality] The lane was narrower than the gap between the lists, so arrows stopped short of the fields; the Link and Remove link buttons moved under the lists and the lane fills the gap.

Known gaps: a drag starts on a column, not on a field; arrows cross when many columns are linked out of order (the grid is the second tab for long files); on Windows and macOS the drag has only been run through synthetic mouse events here.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
