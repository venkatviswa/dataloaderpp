# INT-025 design

## Problem

Mockup 05 needs a SOQL workbench that can only read, says production in words, shows the scope before a record is read, and keeps or exports a result with a manifest that names its source but never the query's text. The window has no Connect yet (INT-023 comes next), and Venkat asked on Dec 14 for an icon-only left rail with very elegant icons.

## Options considered

| Option | For | Against |
|---|---|---|
| Run the query through Bulk 2.0 (`application/bulk_query`) | One read path | A job per query; too slow for a workbench; no live paging |
| REST `query`/`queryAll` with `nextRecordsUrl`, capped (chosen) | Fast for small reads; one call per 2,000 rows; Cancel between pages | Needs its own row cap; large reads go to Bulk |
| Connect from the tree's selection | The page is ready at once | A click in the tree would sign in; the dock never makes requests today |
| Connect when the Query page is shown (chosen) | No request until the person opens Query | The first open of a page waits for the sign-in |

## Chosen approach

- `core/soql.py` reads the text as one SELECT: anything else, a `;`, or `FOR VIEW`, `FOR REFERENCE`, `FOR UPDATE`, `UPDATE TRACKING` and `UPDATE VIEWSTAT` are refused before any request. Quoted values are masked before keywords are looked for, so a value can't fake a clause. Errors never quote the text.
- `SoqlWorkbench.check` runs one `SELECT COUNT()` (not for aggregate queries) and says rows, calls and live or deleted records. `run` reads pages up to the row cap (50,000 by default) and stops between pages on Cancel. A capped result can't be kept or exported.
- `open_as_dataset` streams the rows as CSV through the import service, so the table is RAW_RESTRICTED like any import; `export` keeps it, then exports it with `source` in the manifest: org ID, API version, operation and the SHA-256 of the query.
- Literals stay out of logs and `state.sqlite`: logs carry a fingerprint of the query's shape with every literal made `?`. History lives in the presenter's memory only (20 queries).
- The window: `QueryPresenter` (Qt-free) and `QueryPage`; a run goes on a worker thread and comes back by a queued signal. The page uses the saved `dlpp login` sign-in through `bootstrap.open_connected_reads`; without one, the banner says so and names `dlpp login`.
- The rail: icons only, 44 px square buttons in a 64 px rail, Lucide drawn at a 1.75 line, muted at rest, the text color on hover and the accent when the page is shown, plus a 3 px accent bar and a tinted pill so the selection never rests on color alone (GUI-05). Each page's name is its tooltip and accessible name.

## Interfaces

- `core.soql`: `parse_select(text) -> SoqlStatement`, `count_soql`, `fingerprint`, `query_sha256`, `QueryScope`, `QueryResult`, `QuerySource`, `SoqlReader` (Protocol), errors `SoqlInputError`, `SoqlNotAQueryError`, `SoqlWritesError`, `SoqlRefusedError`, `SoqlAccessDeniedError`, `SoqlResponseInvalidError`, `SoqlRowCapError`, `SoqlCancelledError`.
- `connectors.salesforce.soql.RestSoqlReader(http, api_version)`: `count`, `pages`.
- `application.soql.SoqlWorkbench`: `check`, `run`, `open_as_dataset`, `export`.
- `core.exports.ExportManifest.source: QuerySource | None`; `ExportService.export(..., source=None)`.
- `bootstrap.open_connected_reads(environ, environment_id) -> ConnectedReads` (now with `soql`); `connected_reads` wraps it.
- `ui.query_view.QueryPresenter(connect)`, `QuerySession`; `ui.query_page.QueryPage` with `datasetOpened(str)`; `MainWindow(..., query=)`; `ui.app.query_connector`.
- `ui.icons.svg_bytes(..., stroke=)`, `icon(..., hover=, stroke=)`, `RAIL_STROKE`; `ui.shell.RAIL_WIDTH = 64`, `RAIL_ICON_SIZE`, `RAIL_BUTTON`; `EnvironmentPresenter.is_production`.

## Risks and how the tests cover them

- A write slipping through: `tests/unit/test_core_soql.py` (DML, SOSL, Apex, `;`, write clauses, clauses inside quoted values).
- Literals leaking: `tests/security/test_soql_keeps_no_literals.py` (logs, manifest, state, errors).
- A next page leaving the org or the API: `tests/unit/test_soql_reader.py` (root and locator checks).
- Large reads: the row cap and the refusal to keep a capped result (`test_soql_workbench.py`, `test_ui_query_view.py`).
- The rail losing names or states in a skin: `tests/gui/test_rail.py`, `tests/gui/test_shell_accessibility.py`.
