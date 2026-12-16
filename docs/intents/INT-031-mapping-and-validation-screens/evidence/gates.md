# INT-031 gate run

Code in one commit: 2537f20. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 15, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 4,665 passed, 2 skipped, 5 deselected (70 new). mypy strict (192 source files), ruff, import contracts (7 kept), core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run (stopped since Dec 13); INT-031 is listed in docs/delivery/ci-owed.md.

No new library. No live Salesforce call: the target is a fake schema and record finder; the registry and workspace are real files in a temporary folder.

Live run owed: Map and Validate against Venkat's Developer Edition org with parent lookups signed in (part of the INT-046 end-to-end run).

## Done when

- A table maps to an object, every suggestion needs an accept, Save keeps v1 and v2: `tests/gui/test_mapping_page.py::test_auto_suggest_then_accept_each_row_then_save`, `tests/unit/test_mapping_view.py::test_save_waits_until_every_suggestion_is_reviewed`, `tests/unit/test_mapping_service.py::test_a_change_makes_version_2_and_version_1_still_loads`, `::test_a_saved_version_is_never_replaced`.
- The four tiles and the issues by check for a saved mapping, lookups when signed in, owner fields to translation: `tests/gui/test_validation_page.py`, `tests/unit/test_validation_service.py::test_signed_in_lookups_ask_the_target_once_per_value`, `::test_offline_lookups_are_unknown_and_nothing_is_asked`, `::test_owner_fields_go_to_translation_not_to_the_finder`, `tests/unit/test_validation_view.py`.
- Exclude, Keep clean rows and Export issue rows; the manifest and log hold no value: `tests/gui/test_validation_page.py`, `tests/unit/test_validation_service.py::test_keep_clean_leaves_out_blocked_and_excluded_rows`, `::test_keep_issues_names_each_rows_checks`, `::test_kept_tables_export`, `::test_the_log_has_no_values_columns_or_fields`.
- Map and Validate are real pages in the window; Fix in Prepare opens Prepare: `tests/gui/test_shell_map_validate.py`.
- Map and Validate fit 1,440 px wide with both side panels open, with no clipped button, in all four skins: `tests/gui/test_ui_polish.py::test_the_work_pages_fit_1440_with_both_panes_open` (the INT-054 check, extended to the two pages).
- Validation runs off the window's thread and shares the registry safely: `tests/unit/test_registry_store.py::test_a_background_job_can_read_and_write_while_the_window_does`.
- Red run: `red-run.md`. Screenshots: `screenshots/` (both pages, four skins).

## Review (docs/REVIEW.md, three passes)

No Important findings. Found while closing and fixed:

- [Quality] With the two pages in the window, its minimum width grew to 1,504 px and broke the 1,440 rule. The Map header's pickers and the Validate detail's button row were narrowed (the row count now sits above the buttons), and the layout test now covers both pages, which also caught a clipped Export issue rows button in High contrast.
- [Quality] The Validate page opened with nothing chosen although both pickers showed a table and a mapping, so Run checks stayed off. The page now hands the pickers' choice to the presenter.
- [Security] A run on a worker thread used the registry's SQLite connection from a second thread and failed. The registry now holds one lock around each statement and transaction.

Nits:

- [Quality] Metadata comes from the cache only; with no cache the page says to sign in once (Departures).
- [Quality] Constant rows on the Map page and the owner translation panel are in BACKLOG.md.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
