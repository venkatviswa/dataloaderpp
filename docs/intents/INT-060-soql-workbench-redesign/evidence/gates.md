# INT-060 gate run

Code in one commit: 7f02895. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 15, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 4,992 passed, 2 skipped, 5 deselected (25 more than the INT-059 run). mypy strict, ruff, import contracts (7 kept), core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run (stopped since Dec 13); INT-060 is listed in docs/delivery/ci-owed.md.

No new Python library, font or icon file. No Salesforce call; the screenshots use a scripted reader and the fixture schema.

Owed by Venkat: his look at the SOQL workbench, from `screenshots/` and a run on his Mac.

## Done when

- The layout: `tests/gui/test_query_redesign.py` (title row with the mark, title, environment and chips; the safety card's warning tone in production and quiet tone elsewhere; plain panes, the editor over the results in a vertical splitter and Run as the only primary; line numbers and a monospace font; keywords, strings and numbers in the skin's colors, following a skin change; completion from Ctrl+Space and after two letters; the inspector's facts and the export section; Copy and Ctrl+C; the Context pane steps aside on Query and Prepare).
- The rules without Qt: `tests/unit/test_ui_soql_syntax.py` (tokens and their positions, completion words, the run's facts, the safety chips, copy text, token colors at the skin's contrast and in the contrast pairs in all four skins) and `tests/unit/test_ui_skins.py`.
- Older tests unchanged: `test_query_page.py`, `test_ui_query_view.py`, `test_ui_polish.py`.
- Screenshots: `screenshots/` (12 PNGs). Red run: `red-run.md`.

## Review (docs/REVIEW.md, three passes)

No Important findings. Found while closing and fixed:

- [Correctness] High contrast's panel is the window color, so checking token colors only on backgrounds other than the window left none to check there; `panel_backgrounds` now names the editor's own backgrounds.
- [Quality] The shield on the read-only card drew nothing until it was marked as an inline icon for the theme.
- [Tests] The completion popup makes the offscreen platform print two notices; they are ignored with the other offscreen notices.

Known gaps, in BACKLOG: query tabs, favorites and saved queries; field metadata and the org's API use in the inspector; the Context pane's "No workspace selected" text.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
