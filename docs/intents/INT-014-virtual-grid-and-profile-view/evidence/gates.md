# INT-014 gate run

Cloud workspace, Linux x86_64, 4 CPUs, CPython 3.14.6, Polars and DuckDB from the lockfile, PySide6 6.12.1 offscreen, Dec 14, 2026, on the tree committed as 1e33fde. `bash scripts/check.sh`: 10 of 11 gates passed. Tests: 3,190 passed, 2 skipped. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy). mypy strict and the seven import contracts pass; the scope check and the secret scan over 0c48480..HEAD find nothing.

GitHub Actions is stopped, so the Linux, Windows and macOS gate jobs are owed (`docs/delivery/ci-owed.md`). A hand check on the real window is Venkat's.

## Timing (slow test, 100,000 rows by 24 columns, synthetic)

| Step | Median | Worst |
|---|---|---|
| First page | 0.021 s | 0.033 s |
| First page sorted | 0.029 s | 0.052 s |
| Search across visible columns | 0.061 s | 0.069 s |

The limit in the intent is 3 seconds for the first page.

## Done-when checks

- The page matches the mockup with the 0.2.0 notes, under each skin: `test_the_imported_table_fills_the_grid`, `test_prepare_actions_are_disabled_with_their_reason`, the rail test in `test_shell.py`, screenshots.
- Search, filter, sort, column choice and paging: `test_search_narrows_the_rows`, `test_filters_come_from_the_filter_button`, `test_a_header_click_sorts`, `test_columns_menu_hides_a_column`, the engine and presenter tests, and the slow 100,000-row test.
- Profile panel, Exact or Sampled, formats, issues opening rows: `test_profile_now_fills_the_panel_and_issues_open_rows`, `test_selecting_a_cell_shows_its_column_and_formats_drill`, the presenter issue tests.
- Words, never color alone; named and Tab-reachable under each skin: null and blank as "∅ null" and "␣ blank" (`test_grid_table_model_passes_the_model_tester`), `test_the_data_page_is_named_and_reachable_by_tab_under_each_skin` walks the whole window by Tab with the profile panel filled, for all four skins.
- Red run: `red-run.md`.

## Review (docs/REVIEW.md, three passes)

Two Important findings, fixed before the close:

- [Bugs] Tab stopped inside the grid (Qt's table moves between cells on Tab by default), so keyboard users could not reach the profile panel. The grid now leaves Tab to the window; the arrow keys still move between cells. Found by the new per-skin Tab test.
- [Spec] Excel and Parquet import tables were not treated as tables by the transform service's `is_table`, so they could not be profiled, transformed, exported or planned since INT-051. `IMPORT_STEPS` now covers all three import steps.

Nits:

- [Security] Table bytes are read through the workspace service and held in memory only; log lines carry IDs and counts (`test_preview_service.py`); the missing-column error names no column.
- [Bugs] Under Dark the table's corner button and the scroll bars were white; the skin now styles them.
- [Spec] Charts from EXP-05 are not drawn, as the mockup draws none for 0.2.0; they stay in the backlog.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
