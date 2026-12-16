# INT-064 gate run

Code in one commit: 133239b. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 15, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 5,126 passed, 2 skipped, 5 deselected (24 more than the INT-063 run). mypy strict, ruff, import contracts, core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run (stopped since Dec 13); INT-064 is listed in docs/delivery/ci-owed.md.

No new Python library, font or icon file; the row and tile icons are Lucide SVGs already bundled, and the history rows, the timeline rail and the quality bar are painted with QPainter. No Salesforce call. The job, plan and reconcile services, the journal, the reveal confirm and the retry rules don't change.

Owed by Venkat: his look at the Jobs page from `screenshots/` and a run on his Mac.

## Done when

- The page: `tests/gui/test_jobs_redesign.py` (mark and Create retry table as the one primary; painted history rows with icon, chip, state words and detail; the search hiding rows that don't match; the outcome card and Review errors opening the Errors tab; the five tabs with counts; the quality bar and the stages, also for a running Bulk job; the Records table and its filter; the timeline rail; the artifacts; `RecordsModel` passing the model tester; the repaint in a new skin; the window passing its skin and the Context pane stepping aside on Jobs).
- The rules without Qt: `tests/unit/test_ui_jobs_console.py` (row state word, icon, chip, API word and search; outcome headline and counts line per state; the bar's segments; the stages and their times; the timeline lines; the result files; the reconciled rows with no field values; a Bulk job's records note).
- Older tests unchanged: `test_jobs_page.py`, `test_ui_jobs_view.py`.
- Screenshots: `screenshots/` (20 PNGs). Red run: `red-run.md`.

## Review (docs/REVIEW.md, three passes)

No Important findings. Found while closing and fixed:

- [Correctness] Review errors first counted rows across error groups, which could count a row twice; it now uses the reconciled failed count.
- [Quality] The rule that every UI model has a model test caught `RecordsModel`; it now passes the model tester.

Known gaps: Export results, Open run folder and an API-calls count wait for a service that gives them (BACKLOG); records and error rows for a Bulk job still need the upload rebuilt from the connected schema, and the Records tab says so.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
