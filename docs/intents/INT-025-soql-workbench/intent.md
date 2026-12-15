# INT-025: SOQL workbench

- **Release:** 0.3.0 (connected read)
- **SPEC IDs:** §9.2 (read-only SOQL editor, field and object autocomplete, query preview with fields, filter, expected scope, org and API, `query` and `queryAll` with explicit deleted and archived wording, pagination, export with a restricted manifest, non-query text refused, no unrestricted full-org export by default), EXP-02 (the virtual grid), §18 logging (no SOQL literals in logs or `state.sqlite`), GUI-01, GUI-05
- **ADRs touched:** none
- **Size:** two days part-time; one commit for the code, one for the docs
- **Status:** in progress
- **Mockup:** docs/diagrams/mockups/05-soql-workbench.md (approved by Venkat on Dec 14 with screens 04 to 10)

## Why

A consultant needs to look at what is in the org before mapping and loading: write a read-only query against the verified environment, see how many rows it will touch first, page through the result, and keep it as a dataset or an export with a manifest that says where it came from. On Dec 14 Venkat also chose the icon-only rail and asked that the icons be very elegant.

## Scope

- `src/dataloaderpp/core/soql.py`: `parse_select()` reads one statement into `SoqlStatement` (object, fields, filter, limit, aggregate) without running it, and refuses: empty text, more than 100,000 characters, control characters, an unclosed quote, a `;`, anything that doesn't start with `SELECT` (so DML, SOSL `FIND` and Apex), no `FROM` object, and a `FOR VIEW`, `FOR REFERENCE` or `FOR UPDATE` clause (each changes something in the org). `count_soql()` builds the `SELECT COUNT()` preview with the same `FROM`, `WHERE` and `WITH`. `fingerprint()` hashes the query with every literal replaced, for logs; `query_sha256()` hashes the full text, for the manifest. `QueryScope`, `SoqlPage`, `QueryResult`, `QuerySource`, the `SoqlReader` port, `DEFAULT_ROW_CAP` (50,000) and the errors.
- `src/dataloaderpp/connectors/salesforce/soql.py`: `RestSoqlReader` over the GET-only transport: `count()` and `pages()` on `/query` or `/queryAll`, next pages only on the same path, records flattened (relationship fields as `Owner.Name`, a sub-query as a count of related records), refusals mapped to typed errors that never quote the query or a body.
- `src/dataloaderpp/application/soql/`: `SoqlWorkbench`: `check()` (parse plus the count call), `run()` (pages up to the row cap, cancellable between pages), `open_as_dataset()` (the result as a restricted workspace table through the CSV import) and `export()` (that table through `ExportService`, with the query source in the manifest). Logs carry the fingerprint and counts, never the query.
- `src/dataloaderpp/core/exports.py` and `application/exports/service.py`: `ExportManifest.source` (optional: org ID, API version, operation, query hash) and `export(..., source=)`.
- `src/dataloaderpp/bootstrap.py`: `open_connected_reads()` (the body of `connected_reads` without the context manager, so the window can hold a session) and `ConnectedReads.soql`.
- `src/dataloaderpp/ui/query_view.py`: `QueryPresenter`: the environment shown, the banner text, objects and fields from the schema cache, completion words, check, run, paging (100 rows a page), open as dataset, export and this session's history.
- `src/dataloaderpp/ui/query_page.py`: the Query page as mockup 05: explorer, banner, editor with completion, Include deleted and archived records, Run and Cancel (the run in a worker thread), scope and validity lines, results grid with paging, Open as dataset, and the Export with manifest panel.
- `src/dataloaderpp/ui/shell.py`, `ui/app.py`: the Query page in place of its placeholder; the selected environment goes to it; the status bar's history count.
- Rail: icon-only. `ui/shell.py`, `ui/skins.py`, `ui/icons/`: 64 px rail, every icon at one size and one stroke weight, hover and selected states (selected: tint, accent icon and a left bar), the page name as tooltip and accessible name, in all four skins.

## Out of scope

- Connect, verify, switch and rebind in the window (INT-023): the workbench uses a sign-in saved by `dlpp login`, and says so when there is none.
- Saved queries and the local SQL console (V1, SQL-01); this session's history only.
- Reads over the row cap: they go through a Bulk query job (INT-039), and the workbench says so.
- A `dlpp query` command: not in CLI-14's MVP list.

## Constraints

- No new library. The reader uses the transport `ConnectedReads` already holds (GET only).
- No SOQL text in a log line, an error message or `state.sqlite`; the workbench's history lives in memory for the window's life.
- Production is read-only here and says so in words (GUI-05).
- The ui layer reaches only presenters (GUI-01).
- Tests that must not change: every existing test outside the rail. Assertions that may change, and why: the rail tests that read the button text under the icon, since the rail is now icon-only by Venkat's choice.

## Decisions made before starting

- Row cap 50,000 (mockup 05, approved as drawn); configurable in the service from 1 to 1,000,000.
- Explorer on the left (mockup 05).
- Saved queries wait for V1's SQL console; history is in memory only, because a query's literals are client data.
- `FOR VIEW` and `FOR REFERENCE` are refused like `FOR UPDATE`: they update last-viewed dates, which is a write.
- The count preview runs only for a query with no `GROUP BY` and no aggregate; otherwise the scope says "row count not known before running".
- Rail: 64 px wide, Lucide icons at 20 px with a 1.75 stroke, no text under the icon.

## Open questions

- [x] Row cap, saved queries, explorer side: answered by the approval of mockup 05 as drawn (see Decisions).

## Files that change

- src/dataloaderpp/core/soql.py
- src/dataloaderpp/core/exports.py
- src/dataloaderpp/connectors/salesforce/soql.py
- src/dataloaderpp/application/soql/*
- src/dataloaderpp/application/exports/service.py
- src/dataloaderpp/bootstrap.py
- src/dataloaderpp/ui/query_view.py
- src/dataloaderpp/ui/query_page.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/app.py
- src/dataloaderpp/ui/skins.py
- src/dataloaderpp/ui/icons/*
- src/dataloaderpp/ui/theme.py
- src/dataloaderpp/ui/environments.py
- tests/unit/test_core_soql.py
- tests/unit/test_soql_reader.py
- tests/unit/test_soql_workbench.py
- tests/security/test_soql_keeps_no_literals.py
- tests/gui/test_query_page.py
- tests/gui/test_rail.py
- tests/gui/test_shell.py
- tests/unit/test_ui_query_view.py

## Departures

- `ui/theme.py` changed too: it draws the rail's icons (muted at rest, the text color on hover, the accent when checked, the 1.75 line). `ui/environments.py` gained `is_production`, so the Query page can say Production in words. Both were added to the list above while building.
- `tests/gui/test_shell.py`: the rail test that read each button's text now reads its accessible name, since the rail shows icons only.
- `tests/unit/test_ui_query_view.py` added for the presenter's words (refusals, row cap, paging, history), as the other pages have.
- The window connects when the Query page is shown, not when an environment is picked in the tree, so a click in the tree never signs in.
