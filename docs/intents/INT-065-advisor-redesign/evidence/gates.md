# INT-065 gate run

Code in one commit: a0bade6. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 15, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 5,147 passed, 2 skipped, 5 deselected (21 more than the INT-064 run). mypy strict, ruff, import contracts, core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run for this commit; INT-065 is listed in docs/delivery/ci-owed.md.

No new Python library, font or icon file; the card and summary icons are Lucide SVGs already bundled. No Salesforce call. The advisor service, its rules and the Markdown and JSON exports don't change.

Owed by Venkat: his look at the Advisor page from `screenshots/` and a run on his Mac.

## Done when

- The page: `tests/gui/test_advisor_redesign.py` (mark and Get advice as the one primary; the empty state before advice; the decision summary filled after advice; the cards opening and closing with Show rule IDs; the API table with one row per object; Not checked inside Risks; the full table closed by default; an edit hiding the cards; the repaint in a new skin; the window passing its skin and the Context pane stepping aside).
- The rules without Qt: `tests/unit/test_ui_advisor_decision.py` (order and note for any order, one object, parents first and two passes; each object's API and counts; the total matching the cost line; blocks and warning categories; each line in exactly one card; clear risks on a clean load; rule IDs on every row).
- Older tests unchanged: `test_advisor_page.py`, `test_ui_advisor_view.py`, `test_core_advisor.py`, `test_cli_advise.py`.
- Screenshots: `screenshots/` (16 PNGs). Red run: `red-run.md`.

## Review (docs/REVIEW.md, three passes)

No Important findings. Found while building and fixed:

- [Correctness] The rule labels under each line stayed hidden after a refill because the new row widgets were never shown; each row is now shown when added.
- [Quality] The Context pane still took space on the Advisor page; the page joined the ones where it steps aside.

Known gaps: the window still has no place to declare relationships and external IDs, so offline advice there knows no order between objects (BACKLOG); Create draft plan stays off with its reason.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
