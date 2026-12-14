# INT-039 design

## Problem

Run a large SOQL extract as a Bulk API 2.0 query job and keep the result in a workspace without staging record data outside it, without trusting partial results and without letting the SOQL (which can hold client values) reach logs or errors.

## Options considered

| Option | For | Against |
|---|---|---|
| Write pages to a temporary file, then call `import_csv` | No change to the import service | The temporary file would sit outside the workspace, or in its scratch folder, which the workspace database empties when it opens |
| Join pages in memory, then import bytes | Simple | Holds every page twice in memory |
| Stream pages into the import's own scratch copy (`import_csv_stream`) | Data stays in the workspace; a failure mid-stream deletes the copy and stores nothing | A small change to the import service |

## Chosen approach

`core/bulk_query.py` holds the contracts, the polling policy and the `BulkQuerySource` port. `connectors/salesforce/bulk_query.py` implements the port over REST: POST `/jobs/query` (CSV, comma, LF), GET the job, GET `/results` with `locator` and `maxRecords`, PATCH to abort. `HttpReply` gained reply headers (empty by default, read without regard to case) for `Sforce-Locator` and `Sforce-NumberOfRecords`.

`application/bulk_query/service.py` checks the workspace first, creates the job, polls (1, 2, 4 ... up to 30 seconds), aborts in Salesforce if the next wait would pass the timeout, and hands a page generator to `ImportService.import_csv_stream`. The generator keeps the first page's header, refuses a page with another header, enforces the page and size limits and, after the last page, checks the page counts against the job's records processed. Any of these raises inside the import, so the scratch copy is deleted and nothing is stored. A job with no records stores nothing.

## Interfaces

- `QueryRequest(soql, operation=query|queryAll, page_size=None)`, `QueryJob(id, state, records_processed)`, `ResultPage(body, locator, records)`, `QueryPolicy(...)`, `poll_delays(policy)`.
- `BulkQuerySource`: `create(request)`, `status(job_id)`, `page(job_id, locator, max_records)`, `abort(job_id)`.
- `BulkQueryClient(http: HttpSend, api_version, *, max_page_bytes)`; `HttpSend` adds `post` and `patch` to `get`.
- `BulkQueryService(source, workspaces, imports, *, policy, clock, sleep, logger).run(workspace_id, request, *, active_client) -> QueryExport(job_id, operation, pages, rows, source, table)`.
- `ImportService.import_csv_stream(workspace_id, chunks, options, *, active_client)`.
- Nine error codes, all refused (exit 3).

## Risks and how the tests cover them

- Partial results kept as complete: count mismatch, page limit and header mismatch tests assert nothing is stored and the scratch folder is empty.
- A job left running: the timeout test asserts the abort.
- SOQL or values in logs or errors: the log test and the security test search for the query's words and values.
- A write through the adapter: the security test records every method and path, and checks the client calls only `get`, `post` and `patch`.
