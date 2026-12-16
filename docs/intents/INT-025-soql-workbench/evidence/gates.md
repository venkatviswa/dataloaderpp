# INT-025 gate run

Code in one commit: bf23123. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 15, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 4,539 passed, 2 skipped, 5 deselected (90 new). mypy strict (179 source files), ruff, import contracts, core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run (stopped since Dec 13); INT-025 is listed in docs/delivery/ci-owed.md.

No new library. No live Salesforce call: the reader is scripted in tests, and `RestSoqlReader` is tested over a fake GET transport.

Live run owed: a query against Venkat's Developer Edition org from the Query page, after `dlpp login` (part of the INT-046 end-to-end run).

## Done when

- Only SELECT runs; write clauses and a second statement are refused before any request: `tests/unit/test_core_soql.py`, `tests/gui/test_query_page.py::test_a_non_query_is_refused_in_words`.
- Scope before reading (rows, calls, live or deleted): `test_soql_workbench.py`, `test_query_page.py::test_check_shows_the_scope_and_validity`.
- Results with paging, row cap, Cancel: `test_soql_workbench.py`, `test_query_page.py::test_run_fills_the_grid_and_pages`, `tests/unit/test_ui_query_view.py`.
- Open as dataset and export with a source manifest: `test_query_page.py::test_open_as_dataset_keeps_a_table`, `::test_export_writes_a_file_with_a_manifest`, `test_soql_workbench.py`, `tests/unit/test_export_service.py`.
- Production in words; no sign-in says `dlpp login`: `test_query_page.py` banner tests and the window test.
- No literal in logs, state or the manifest: `tests/security/test_soql_keeps_no_literals.py`.
- Icon-only rail, names as tooltips, hover and selection in every skin: `tests/gui/test_rail.py`, `tests/gui/test_shell.py`, `tests/gui/test_shell_accessibility.py`.
- Red run: `red-run.md`.
- Screenshots: `screenshots/` (the four skins and the rail at 2×).

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Quality] Check scope and the first open of the page wait on the network in the window's thread (one `SELECT COUNT()` call, and the sign-in and global describe); Run itself is on a worker. Moving those onto a worker can come with INT-023's Connect.
- [Security] The banner shows the org ID, as mockup 05 draws it; the query text is never written to disk, and history is lost when the window closes.
- [Quality] The SOQL editor had no rule in the skins and drew white in Dark; a `QPlainTextEdit` rule now follows each skin (found from the screenshots).
- [Quality] Saved queries (V1, per the mockup's notes) are not built; history is for this session only.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
