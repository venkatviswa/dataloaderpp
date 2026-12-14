# INT-014: Virtual grid and profile view

- **Release:** 0.2.0 (offline studio)
- **SPEC IDs:** EXP-02, EXP-05, EXP-03, EXP-06, GUI-01, GUI-03, GUI-05
- **ADRs touched:** none
- **Size:** two days part-time, one commit for the code, one for the docs
- **Status:** in progress
- **Mockup:** docs/diagrams/mockups/grid-profile.md (approved by Venkat on Dec 14 as drawn)

## Why

Venkat approved the grid and profile mockup on Dec 14 ("That's good too"). Today a table can be imported, transformed and profiled from the terminal only. This intent puts it on the Data page: browse a large table page by page, search, filter and sort it, choose columns, and read each column's profile with the issues it found, each one opening the rows it affects.

## Scope

- `src/dataloaderpp/core/preview.py` (new): contracts for a grid request and a page. `FilterOp` (contains, equals, is blank, is not blank), `ColumnFilter`, `Drill` (rows behind one issue: blank, off-type, repeated, or one format shape), `GridQuery` (search, filters, drill, sort, visible columns, offset, page size 1 to 1,000), `GridPage` (columns, rows as text or None, row numbers, total and matched rows, offset), `FormatShare` (a shape such as "(999) 999-9999" and its count), `TableChoice`.
- `src/dataloaderpp/engines/preview.py` (new, Polars): load a table artifact's bytes into memory (never written out again), every column as its text form; date-times are formatted inside Polars, so Python needs no zone data. Page with search across the visible columns, filters, drill, a stable sort (ties by row number), and the shapes of a column's values (digits → 9, letters → A, top five and the rest).
- `src/dataloaderpp/application/preview/` (new): `PreviewService(workspaces)`. `tables()` lists a workspace's tables (imports, transforms, recipe runs, retries) with step and size, newest first; `open()` reads one through the workspace service (checksum checked) and returns a `TablePreview` with `page()`, `formats()` and the latest stored profile of that table, if any. Logs IDs and counts only.
- `src/dataloaderpp/bootstrap.py`: `OfflineServices.previews` (see Departures).
- `src/dataloaderpp/ui/data_view.py` (new, no Qt): `DataPresenter`, the Data page's only link to the services (GUI-01). Table choice, paging text ("Rows 1 to 100 of 48,213"), the row count ("48,213 rows, no filter" or "1,204 of 48,213 rows match"), search, filters, sort ("Sort: Legacy_Id ↑"), column choice ("Columns (8 of 24)"), header text with the inferred type ("Phone text", "Fax empty", "AnnualRevenue mixed", "Legacy_Id text · ID?"), the column profile rows with Exact or Sampled, formats found, the issues list from the profile flags with the rows each one opens, the advice line, and "Profile now" through `ProfileService` when the table has no profile.
- `src/dataloaderpp/ui/data_page.py` (new, Qt): the Data page from the mockup. A `QAbstractTableModel` over one page (`GridTableModel`), the toolbar, the search box, the filter dialog, the Columns menu, header-click sort, ‹ Prev and Next ›, "Counts exact · first page in N s", the profile panel and the issues list with a button per issue that opens its rows. Null shows as "∅ null" and blank as "␣ blank", in words.
- `src/dataloaderpp/ui/shell.py`: the Data page hosts the grid; the Profile rail button opens the same page with the profile panel focused; the Data placeholder note goes. The open workspace's tables reload when a workspace opens.
- `src/dataloaderpp/ui/app.py`: builds the services through `offline_services()`.
- `tests/gui/harness/services.py`: the fake services gain import, preview and profile services.

## Out of scope

- Importing from the window, Re-import options, Add fix step, Exclude column and Open in Prepare: the Prepare screen (INT-018, mockup 03). They show, disabled, with that reason.
- Charts (histograms, missingness bars): EXP-05 lists them; the mockup draws none for 0.2.0. Backlog.
- Outliers, comparison and drift (EXP-07, EXP-08): V1.
- Editing cells: the grid is read-only; changes go through transforms.

## Constraints

- No new library. In particular no `tzdata` and no `pyarrow`: date-times stay inside Polars until they are text.
- First page of a 100,000-row, 24-column table within 3 seconds on this workspace (BUILD_PLAN); a `slow` test measures it.
- Table bytes are read through the workspace service only, held in memory and never written to disk by the grid. No record value goes to a log line, an error or `preferences.toml` (STO-01, ENC-06).
- The profile panel shows counts and shapes only; it shows top values only when the stored profile was made with include values on.
- Never color alone (GUI-05): null, blank, issues and the sampled label are words with a symbol.
- Tests that must not change: all existing tests. Assertions that may change, and why: `tests/gui/test_shell.py`'s rail test reads the Data page's 0.2.0 note, which goes; it now checks the grid is there.

## Decisions made before starting

- Mockup approved as drawn (Venkat, Dec 14), with the 0.2.0 notes in `docs/diagrams/mockups/grid-profile.md`: shapes instead of sample values, tables named by step and size, Prepare actions disabled.
- Paging, not endless scroll: the mockup draws 100-row pages with Prev and Next; the page size comes from the grid's own setting (100).
- Polars in memory, not DuckDB over a scratch file, so restricted bytes are never copied to disk for browsing.
- The open question in BACKLOG about `tzdata` before INT-014 is answered by formatting inside Polars; the backlog row is closed.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/preview.py
- src/dataloaderpp/engines/preview.py
- src/dataloaderpp/application/preview/__init__.py
- src/dataloaderpp/application/preview/service.py
- src/dataloaderpp/application/transforms/service.py
- src/dataloaderpp/bootstrap.py
- src/dataloaderpp/ui/data_view.py
- src/dataloaderpp/ui/data_page.py
- src/dataloaderpp/ui/presenter.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/skins.py
- src/dataloaderpp/ui/app.py
- tests/unit/test_core_preview.py
- tests/unit/test_preview_engine.py
- tests/unit/test_preview_service.py
- tests/unit/test_ui_data_view.py
- tests/gui/test_data_page.py
- tests/gui/test_shell.py
- tests/gui/harness/services.py
- docs/diagrams/mockups/grid-profile.md

## Departures

- `application/transforms`: `is_table` now accepts the Excel and Parquet import steps (`IMPORT_STEPS`). Since INT-051 those tables could not be profiled, transformed, exported or planned; the grid needs them.
- `bootstrap.py`: the preview service is a field of `OfflineServices`, which the app now uses, instead of a new `desktop_services()`.
- `core.preview.DrillKind.NOT_SHAPE` added, so the mixed-format issue opens every row that is not the common shape.
- The toolbar is on two rows, with search beside the filters, so the window fits a 1,440-pixel screen.
- `ui/skins.py`: the table's corner button and the scroll bars follow the skin; under Dark they were white.
- `ShellPresenter.open_workspace_scope` added, so the shell can hand the page the open workspace's scope.
- The Quick import tooltip now reads "Quick offline import arrives later in release 0.2.0."; the timing label reads "page in", since it is measured on every page.
- The grid stops taking Tab (arrow keys still move between cells), so Tab reaches the profile panel.
- The grid model is tested in `tests/gui/test_data_page.py`, not `tests/gui/test_models.py`; the per-skin naming and Tab check for the page is there too, and `tests/gui/test_shell_accessibility.py` is unchanged.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_core_preview.py | page size 1 to 1,000; offsets not negative; a drill names a column; contracts frozen | `dataloaderpp.core.preview` missing |
| tests/unit/test_preview_engine.py | text form of every column, nulls kept; search across visible columns, case ignored; each filter op; sort both ways, ties by row number; drill to blank, off-type, repeated and one shape; shapes with shares; a page past the end is empty; 100,000 rows first page within 3 s (slow) | `dataloaderpp.engines.preview` missing |
| tests/unit/test_preview_service.py | lists tables only, newest first; opens through the workspace (scope and archive checks); latest stored profile found; logs hold no value | `dataloaderpp.application.preview` missing |
| tests/unit/test_ui_data_view.py | paging and row-count text; header type text; sort text; columns text; profile rows with Exact or Sampled; formats; issues from flags with counts and drill; advice; Prepare actions disabled with a reason | `dataloaderpp.ui.data_view` missing |
| tests/gui/test_data_page.py | the page matches the mockup; Next and Prev; search; header click sorts; a column hidden; an issue opens its rows; Profile now; the grid model passes the model tester | `dataloaderpp.ui.data_page` missing |

## Done when

- [x] The Data page matches the mockup with the 0.2.0 notes, under each skin
- [x] Search, filter, sort, column choice and paging work over a table artifact; the first page of 100,000 rows shows within 3 seconds
- [x] The profile panel shows the selected column's counts, Exact or Sampled, and formats found; issues open the affected rows
- [x] Null, blank, issues and the sampled label are words, never color alone; every widget named and reachable by Tab under each skin
- [x] Full gate green (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit

Closed on local checks. Owed: the Linux, Windows and macOS CI run (GitHub Actions is stopped, `docs/delivery/ci-owed.md`) and Venkat's hand check of the real window under each skin.
