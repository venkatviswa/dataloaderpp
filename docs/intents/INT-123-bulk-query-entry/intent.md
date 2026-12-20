# INT-123: Run a Bulk query from the Query tool and the CLI

- **Release:** 0.4.0 (MVP loader)
- **SPEC IDs:** §9.3 (Bulk API 2.0 query for large extracts), §9.2 (query and queryAll), EXP-01 (results become a workspace table), BUD-03
- **ADRs touched:** none expected
- **Size:** two days part-time; split into a (Query tool) and b (CLI) if it grows
- **Status:** done (Dec 20, 2026; added Dec 19 from the Bulk API 2.0 parity review, Venkat: "Add all three"; boards 26 and 27 approved Dec 20, Venkat: "Build it")
- **Mockup:** boards 26 (Run as Bulk job) and 27 (running, done, refused, `dlpp query --bulk`) on the canvas page "Bulk query (Dec 19)"

## Why

When a query is too big for the Query tool, the app already says "run larger reads as a Bulk query job", but there is no way to start one. People need a button and a command that do it.

## Scope

- `ui/query_view.py`, `ui/query_page.py`, `ui/query_widgets.py`: a "Run as Bulk job" action beside Run, shown when the row cap is hit and always in a menu. It shows state, records so far, Cancel (aborts the job), and ends with "Open as dataset", as the REST result does.
- `core/soql.py`: a Bulk gate that refuses SOQL Bulk query can't run (GROUP BY, OFFSET, TYPEOF, aggregate functions including COUNT(), FIELDS(), parent-to-child subqueries, compound address and geolocation fields) with a plain reason.
- `core/bulk_query.py`: a hint when LIMIT or ORDER BY will turn off PK chunking on a large object; read `isPkChunkingSupported` from the job and show it in the job details.
- New `cli/commands/query.py` and `cli/main.py`: `dlpp query "<SOQL>" --workspace W --client C [--all] [--bulk] [--out FILE]`, saving the result as a workspace table or a CSV.
- `application/bulk_query/service.py`: called from both entry points (already built in INT-039).
- The row cap message in `core/soql.py` and `ui/query_view.py` points at the new action by name.
- Moved here from INT-122 (Dec 19, 2026): query result pages past 64 MB. INT-122 streams ingest result files only, because `tests/security/test_bulk_query_read_only.py` allows the query connector to call only `get`, `post` and `patch`, and that test must not be weakened. Wire the query client with a transport whose reply cap fits a page (up to 1 GB), or ask Venkat to change that test, and prove a 300 MB synthetic page.

## Out of scope

- Parallel result pages (INT-129, 0.6.0).
- Saved SOQL (separate undrawn detail).

## Constraints

- Read only: Bulk query never writes. queryAll keeps its explicit deleted-record wording (§9.2).
- Query job counts toward DailyBulkV2QueryJobs: show the budget line before starting (BUD-03).
- No new libraries.
- Tests that must not change: `test_bulk_query_client.py`, `test_bulk_query_service.py` existing cases.

## Decisions made before starting

- "Run as Bulk job" is offered on the row cap message and from a menu; it is never automatic.
- The SOQL gate runs before the job is created, so a refused query costs no job.
- CLI exit codes follow the existing `exit_codes` mapping for Bulk query errors.

## Open questions

- [x] Does the Query tool need a mockup board first, as INT-116 had? Yes: boards 26 and 27, approved Dec 20.

## Decisions made while building

- `dlpp query` names its environment with `--env`, as an environment ID or as CLIENT/FAMILY/ENVIRONMENT (`--env Acme/Core/UAT`). Board 27's command line leaves the environment out, but the command can't run without one; the inspector's example in the Query tool shows `--env` too.
- With `--out` the result is kept as a workspace table and also written to the file, with a manifest, so the table stays in the workspace either way. `--overwrite` replaces an existing file.
- A plain `dlpp query` past the 50,000-row cap is refused (exit 3) with the row-cap error, which names `dlpp query --bulk`. A query Bulk can't run is a usage error (exit 2, `soql_bulk_unsupported`). The soql_* codes were not mapped before and would have exited as internal errors; they are now in `exit_codes.py` (usage for a query that can't be read or run as given, refused for the org's answers, the row cap and a cancel).
- In text mode `dlpp query --bulk` prints one line per job state and per file read on stderr, and Ctrl+C aborts the job at Salesforce instead of leaving it running.
- Query pages up to 1 GiB (`QUERY_PAGE_BYTES`): the Bulk query client gets its own copy of the session's transport with that answer cap (`SalesforceHttp.with_reply_cap`), so it still calls only `get`, `post` and `patch` and `tests/security/test_bulk_query_read_only.py` passes unchanged. The shared transport and every other answer keep 64 MiB. `QueryPolicy`'s own default stays 256 MiB; the app passes the larger ceiling.
- The Bulk gate runs first in `BulkQueryService.run`, so the CLI, the window and any later caller are refused before a job exists. Address and location fields are found from the object's describe; if the describe can't be read, the gate checks the rest and Salesforce refuses those fields itself.
- The ORDER BY / LIMIT hint shows only when the scope count says 100,000 rows or more (`LARGE_JOB_ROWS`), since chunking doesn't matter on a small job. Remove ORDER BY rewrites the query and reviews it again.
- Progress waits are cut into half-second slices only when a cancel check is passed, so Cancel job answers within a second while the existing service tests, which count the sleeps, are unchanged.
- Cancel while the job runs aborts it at Salesforce; Cancel while its files are read stops without an abort (the job is already done). Nothing is kept either way.
- The Bulk panel sits inside the Results card, above the title row, so the page's splitter and its existing GUI test are unchanged.
- Today's Bulk query job budget is read from `/limits` (`DailyBulkV2QueryJobs`) when the panel opens; if it can't be read, the panel says so and Start stays on.

## Files that change

- src/dataloaderpp/ui/query_view.py
- src/dataloaderpp/ui/query_page.py
- src/dataloaderpp/ui/query_widgets.py
- src/dataloaderpp/ui/app.py
- src/dataloaderpp/core/soql.py
- src/dataloaderpp/core/bulk_query.py
- src/dataloaderpp/application/bulk_query/service.py
- src/dataloaderpp/application/bulk_query/__init__.py
- src/dataloaderpp/connectors/salesforce/bulk_query.py
- src/dataloaderpp/connectors/salesforce/transport.py
- src/dataloaderpp/bootstrap.py
- src/dataloaderpp/cli/commands/query.py
- src/dataloaderpp/cli/main.py
- src/dataloaderpp/cli/exit_codes.py
- src/dataloaderpp/ui/help/CLI_GUIDE.md
- tests/unit/test_core_soql.py
- tests/unit/test_core_bulk_query.py
- tests/unit/test_bulk_query_service.py
- tests/unit/test_query_page_size.py
- tests/unit/test_ui_query_view.py
- tests/unit/test_cli_query.py
- tests/gui/test_query_bulk.py

## Departures

- More files than planned: `ui/app.py` and `bootstrap.py` wire the Bulk query client, its page ceiling, the limits and the workspace tables into the Query page's session (the client was built in INT-039 but never wired); `connectors/salesforce/transport.py` gains `with_reply_cap`; `connectors/salesforce/bulk_query.py` reads `isPkChunkingSupported`; `application/bulk_query/__init__.py` exports `QueryProgress`; `cli/exit_codes.py` maps the soql_* codes; `docs/CLI_GUIDE.md` lists `query`, and its copy in the in-app guide (`ui/help/CLI_GUIDE.md`) is kept the same.
- `test_bulk_query_service.py` gains five new cases (progress, cancel while running, cancel while reading, the Bulk gate before create, chunking read from the job); its existing cases are unchanged, as the intent asks. `test_query_page_size.py` (the 300 MB page) and `tests/gui/test_query_bulk.py` (the flow through real widgets) are new.
- The CLI test uses a one-page fake job, not two; the service tests already cover several pages.
- `--env` is added to the board's command (see Decisions).

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| test_core_soql.py | GROUP BY, OFFSET, TYPEOF, COUNT() and MAX(), FIELDS(), a child subquery, address fields: each refused for Bulk, named in the reason | `SoqlBulkUnsupportedError` missing (collection error) |
| test_core_soql.py | ORDER BY found after the object; Remove ORDER BY keeps the rest; every reason listed once | collection error |
| test_core_bulk_query.py | ORDER BY or LIMIT on 100,000 rows or more gets the chunking hint; a small job gets none | no `chunking_hint` |
| test_core_bulk_query.py | a job may say whether it splits into chunks; the app's page ceiling is 1 GiB | no `pk_chunking`, no `QUERY_PAGE_BYTES` |
| test_bulk_query_service.py | progress after create, each wait and each file; cancel while running aborts; cancel while reading keeps nothing; the gate refuses before create | `QueryProgress` missing (collection error) |
| test_query_page_size.py | a 300 MB synthetic page read through the query client's transport; the shared transport still refuses 64 MiB; the cap copy refuses below one byte | `QUERY_PAGE_BYTES` missing (collection error) |
| test_ui_query_view.py | the row-cap message offers Run as Bulk job; review shows budget, hint and why Start is off; a refusal names its reason; start keeps the table; Done line; cancel words | `QueryProgress` missing (collection error) |
| test_cli_query.py | plain run keeps a table; `--all` uses queryAll; `--out` writes a file; a capped run names `--bulk`; `--bulk` sends one job create only; board text; refused before any job | no command |
| tests/gui/test_query_bulk.py | Run ▾ menu; review starts no job; Start keeps the table; refused panel; Cancel job | (added after the page was wired) |

## Done when

- [x] A Bulk query can be started, watched, cancelled and opened as a dataset from the Query tool (the rows are kept as a workspace table when it ends, as board 27 shows)
- [x] `dlpp query --bulk` saves the result as a workspace table or CSV
- [x] Every unsupported SOQL form in the guide's list is refused before a job is created
- [x] A 300 MB synthetic query page is read (moved here from INT-122)
- [x] Full gate green (`bash scripts/check.sh`), apart from the dependency audit this workspace can't reach (`evidence/gates.md`)
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
