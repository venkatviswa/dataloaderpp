# INT-014 design

## Problem

The approved grid and profile mockup puts a table on the Data page: pages of rows, search, filters, sort, column choice, and a profile panel whose issues open the rows they affect. It must stay quick on 100,000 rows, keep restricted bytes off the disk, show every value state in words (GUI-05) and keep every rule out of the widgets (GUI-01).

## Options considered

| Option | For | Against |
|---|---|---|
| DuckDB over a scratch copy of the table | SQL for search and sort; spills to disk | Copies restricted bytes to a scratch file just to browse; one more file to clean up |
| Polars in memory, every column as text | No copy on disk; one cast at open; search and shapes are string expressions; zone-aware date-times are formatted inside Polars, so no `tzdata` | The whole table sits in memory while it is open |
| Endless scroll with a lazy model | Feels native | The mockup draws 100-row pages; harder to say what a count covers |
| Pages of 100 with Prev and Next | Matches the mockup; one count line says what is shown | Two clicks to move far |

## Chosen approach

- **Contracts.** `core/preview.py`: a frozen `GridQuery` (search, filters, one drill, one sort, visible columns, offset, page size 1 to 1,000) and `GridPage` (text or None per cell, row numbers, total and matched counts). Errors name no column.
- **Engine.** `engines/preview.py` loads a table artifact into a `TableFrame` with the lineage column as row numbers. Filters and search are case-insensitive literals over the visible columns. Sort puts nulls last, numbers in number order and ties by row number. A shape maps digits to 9 and letters to A, cut at 40 characters. Drills select blank, off-type (the same patterns as the DuckDB profiler), repeated, one shape, or every shape but one.
- **Service.** `PreviewService` lists a workspace's table artifacts newest first with their kind, reads one through the workspace service (checksum and scope checked) together with its latest stored profile, and logs IDs and counts only. `OfflineServices.previews` builds it.
- **Presenter.** `ui/data_view.py`, no Qt: every text on the page, the issues derived from the profile flags (mixed type, mixed format, candidate ID with repeats, all null, constant, high cardinality), each with the drill it opens, and Profile now through `ProfileService`.
- **Page.** `ui/data_page.py`: `GridTableModel` over one page, two toolbar rows so the window fits 1,440 pixels, the profile panel, null as "∅ null" and blank as "␣ blank" in italics. Tab leaves the grid; the arrow keys move between cells. Prepare actions show disabled with their reason.
- **Shell.** The Data and Profile rail buttons open the page; Profile focuses the panel. Opening a workspace loads its tables.

## Interfaces

- `core.preview`: `MAX_PAGE`, `FilterOp`, `ColumnFilter`, `DrillKind`, `Drill`, `SortOrder`, `GridQuery`, `GridPage`, `FormatShare`, `ColumnFormats`, `TableKind`, `TableChoice`, `PreviewColumnMissingError`.
- `engines.preview`: `TableFrame`, `load_table(content) -> TableFrame`, `page(table, query) -> GridPage`, `column_formats(table, column, limit=5) -> ColumnFormats`.
- `application.preview`: `TablePreview` (`columns`, `rows`, `page()`, `formats()`, `profile`), `preview_table(artifact_id, content, profile)`, `PreviewService(workspaces, logger=None)` with `tables(workspace_id, scope)` and `open(workspace_id, artifact_id, scope)`.
- `application.transforms.IMPORT_STEPS`; `is_table` accepts the CSV, Excel and Parquet import steps.
- `bootstrap.OfflineServices.previews`.
- `ui.data_view.DataPresenter(previews, profiles)`; `ui.data_page.GridTableModel`, `FilterDialog`, `DataPage(presenter)` (signal `message(str)`).
- `ui.presenter.ShellPresenter.open_workspace_scope`; `ui.shell.MainWindow(presenter, environments=None, *, data=None)`.

## Risks and how the tests cover them

- Slow on large tables: the `slow` test pages, sorts and searches 100,000 rows by 24 columns (first page 0.021 s median here).
- A value reaches a log or an error: `test_preview_service.py` checks the log lines; `PreviewColumnMissingError` names no column.
- An issue opens the wrong rows: each drill kind has an engine test, and the presenter tests check which drill each issue opens.
- The grid model breaks Qt's rules: `qtmodeltester` in `test_data_page.py`.
- Keyboard users trapped in the grid, or controls without names: the per-skin test in `test_data_page.py` walks the whole window by Tab with the profile panel filled.
