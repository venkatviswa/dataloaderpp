# INT-039: Bulk 2.0 query adapter

- **Release:** 0.4.0 (MVP loader)
- **SPEC IDs:** §9.3 (Bulk API 2.0 query for large extracts), §9.2 (query and queryAll with explicit deleted-record semantics), EXP-01 (results become a workspace table), BUD-03 (query jobs are counted by Salesforce)
- **ADRs touched:** none
- **Size:** two days part-time, one commit for the code, one for the docs
- **Status:** in progress
- **Mockup:** none

## Why

A large export ("all 400,000 contacts with their account keys") is too big for REST query paging. Bulk 2.0 runs it as a server-side query job; this intent adds the adapter that starts the job, waits for it, reads every result page and keeps the result as a table in the workspace, ready to profile, prepare and export like an imported file.

## Scope

- `src/dataloaderpp/core/bulk_query.py` (new):
  - `QueryOperation` (`query`, `queryAll`: queryAll includes deleted and archived records, said in its docstring), `QueryJobState` (Salesforce's five states).
  - `QueryRequest` (SOQL text that starts with SELECT, at most 100,000 characters, no control characters; operation; optional page size 1 to 1,000,000), `QueryJob` (job ID checked against the `750` key prefix, state, records processed), `ResultPage` (CSV bytes, the next locator or none, the page's record count).
  - `QueryPolicy`: first poll after 1 second, doubling to at most 30, give up after 60 minutes; at most 10,000 pages and 256 MiB per page. `poll_delays(policy)`.
  - The `BulkQuerySource` port: `create`, `status`, `page`, `abort`.
  - Errors with codes, none quoting SOQL, a response body or a value: input invalid, request refused (with Salesforce's error code when it sends one, such as `MALFORMED_QUERY`), access denied, job failed, job aborted, timed out, response invalid, results incomplete.
- `src/dataloaderpp/connectors/salesforce/bulk_query.py` (new): `BulkQueryClient(http, api_version)` implements the port over `/services/data/vNN.0/jobs/query` (API 60.0 or later): POST to create (CSV, comma, LF), GET status, GET results with `locator` and `maxRecords`, PATCH to abort. Job IDs and locators are pattern-checked before they go into a path. `HttpReply` gains reply headers (empty by default) so the client can read `Sforce-Locator` and `Sforce-NumberOfRecords`.
- `src/dataloaderpp/application/bulk_query/` (new): `BulkQueryService.run(workspace_id, request, *, active_client)` refuses an archived workspace, creates the job, polls with the policy's delays (aborting the job on timeout), streams every page into the CSV import (the header once; a page whose header differs is refused), checks the page counts add up to the job's records processed before anything is stored, and stores the result as a restricted source and table pair. A job with no records stores nothing. Logs carry the job ID, operation, pages and counts; never the SOQL.
- `src/dataloaderpp/application/imports/service.py`: `ImportService.import_csv_stream(workspace_id, chunks, options, *, active_client)` writes chunks straight into the import's scratch copy (the scratch folder is emptied when the workspace database opens, so a file cannot be staged there first); `import_csv` shares the same steps.
- `src/dataloaderpp/cli/exit_codes.py`: the new error codes.

## Out of scope

- A connected CLI or screen for it: `dlpp query` comes with the CLI read commands (INT-032) once sign-in exists (INT-021, INT-022); the SOQL workbench is INT-025.
- Parallel result download and resuming a query after the app closes: later, with the job journal (INT-036) if real runs need it.
- Counting query jobs in the budget estimate (BUD-02's query jobs): with the read paths' plans.
- The real HTTP transport: from the sign-in intents.

## Constraints

- Core imports stdlib, Pydantic and core only; application imports core only; connectors import core only.
- The adapter never sends a write to records: its only POST creates a query job and its only PATCH aborts one; a test proves no other method or path is used.
- No record value in logs, errors or state; the result is stored only as a restricted workspace artifact. No temporary file outside the workspace.
- No new library. Synthetic data only, from a fake transport. No live Salesforce call.
- Tests that must not change: all existing tests.

## Decisions made before starting

- Results are stored through the existing CSV import (streamed, not staged), so a query result gets the same artifacts, checks and lineage as an imported file.
- A result with no rows stores nothing and says so.
- Timing out aborts the job in Salesforce so it stops using the org's resources.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/bulk_query.py
- src/dataloaderpp/connectors/salesforce/bulk_query.py
- src/dataloaderpp/connectors/salesforce/schema/client.py
- src/dataloaderpp/application/bulk_query/__init__.py
- src/dataloaderpp/application/bulk_query/service.py
- src/dataloaderpp/application/imports/service.py
- src/dataloaderpp/cli/exit_codes.py
- tests/unit/test_core_bulk_query.py
- tests/unit/test_bulk_query_client.py
- tests/unit/test_bulk_query_service.py
- tests/security/test_bulk_query_read_only.py
- tests/fixtures/bulk_query/*

## Departures

- `src/dataloaderpp/application/bulk_query/service.py`: takes `WorkspaceService` as well as `ImportService`, because the archived-workspace check runs before the job is created.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_core_bulk_query.py | request, job and page contracts; policy delays; port shape | module missing |
| tests/unit/test_bulk_query_client.py | paths and bodies sent; status and page parsing; locator end; HTTP failures typed without the body | module missing |
| tests/unit/test_bulk_query_service.py | polling to complete, failed, aborted, timeout with abort; pages joined with one header; counts checked; stored as a table; empty result; archived workspace; log | module missing |
| tests/security/test_bulk_query_read_only.py | only the query job paths and methods are used; nothing quotes SOQL or a value | module missing |
