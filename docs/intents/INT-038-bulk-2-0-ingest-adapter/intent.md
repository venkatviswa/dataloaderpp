# INT-038: Bulk 2.0 ingest adapter

- **Release:** 0.4.0 (MVP loader)
- **SPEC IDs:** §9.3 (Bulk API 2.0 ingest), LDS-01 (assignment rule ID for Case and Lead), LDS-05 (records and bytes per job), LDS-08 (column delimiter and line ending), §11.2 (job states), T-09 (no duplicate writes after a timeout)
- **ADRs touched:** none
- **Size:** two days part-time, one commit for the code, one for the docs
- **Status:** done
- **Mockup:** none

## Why

Large loads go through Bulk API 2.0: create a job, upload one CSV, mark the upload complete, wait while Salesforce processes it, then download the success, failure and unprocessed files. Each step can fail on its own, and what a failure means depends on the step: nothing is saved until the upload is marked complete, so a failure before that point is safe to report as "not sent", while a lost answer after it means the job may still be running and has to be watched, not sent again.

## Scope

- `src/dataloaderpp/core/bulk_ingest.py` (new):
  - `IngestJobState` (Open, UploadComplete, InProgress, JobComplete, Failed, Aborted) and `IngestJob` (Salesforce job ID, state, records processed and failed).
  - `IngestTarget` (object, insert/update/upsert, external ID field, column delimiter, line ending, assignment rule ID), read from the job properties that `bulk_job_properties` builds (INT-034), with `properties()` for the request.
  - `IngestUpload`: the input row numbers and the CSV, up to 100 MB.
  - `IngestPolicy` (first and longest wait between status reads, how long to wait, largest result file) and its delays.
  - The `BulkIngestSink` port and errors with codes: input refused, refused by Salesforce, access denied, no usable answer, result too large, still running when the wait ran out.
- `src/dataloaderpp/connectors/salesforce/bulk_ingest.py` (new): `BulkIngestClient` over `/services/data/vNN.0/jobs/ingest` through the same `HttpWrite` port as INT-037: POST creates (the job must come back Open), PUT `/batches` uploads the CSV, PATCH `UploadComplete` or `Aborted`, GET reads the job and the three result files. Job IDs are pattern-checked before a path; refusals carry Salesforce's error code only.
- `src/dataloaderpp/application/jobs/bulk_ingest.py` (new): `BulkIngestRun`:
  - Before anything is sent: a Bulk ingest job, the target's operation is the plan's, the upload covers every expected row once, and its header and record count fit the target (an update has `Id`, an upsert has its external ID column, an insert has no `Id`).
  - `begin_submit` first, then create. A refused or unanswered create saved nothing (no data was uploaded): the job ends Failed with every row unprocessed.
  - The Salesforce job ID is journaled (Running) before the upload. A failed upload, or a refused upload-complete, aborts the Salesforce job and ends Failed with every row unprocessed.
  - An unanswered upload-complete is checked by reading the job: still Open means it never started, so it is aborted; anything else is watched.
  - Watching reads the job with growing waits until it finishes. If the wait runs out or a status read gets no answer, the job stays Running in the journal and `resume` picks it up later; it is never aborted or sent again for that.
  - When the job ends (complete, failed or aborted in Salesforce), the three result files are downloaded and kept as restricted artifacts, and their row counts decide Succeeded, Partial, Failed or Unknown. A collection that stops halfway is resumed without storing a file twice.
  - `resume` continues a Running job (watch, then collect) or a Collecting one (collect).
  - Logs carry IDs, states, counts and error codes only.
- `src/dataloaderpp/core/journal.py` and `src/dataloaderpp/application/jobs/service.py`: a `submit_refused` reason and step, from Submitting to Unknown, for a submission Salesforce refused before giving a handle.
- `src/dataloaderpp/cli/exit_codes.py`: the new error codes.

## Out of scope

- Matching result rows to input rows, the error workbench and retry plans (INT-040). The result files are kept exactly as Salesforce sends them.
- A plan that needs more than one Bulk job (over the records or bytes per job): refused here with a clear error; splitting one plan across several jobs goes to the backlog. (Built later by INT-119.)
- Cancelling a running job at the user's request (INT-045 and the Jobs screen), and Bulk delete and hard delete (V1).
- The HTTP transport behind the sign-in (INT-021) and `dlpp run` (INT-045).

## Constraints

- Core imports stdlib, Pydantic and core only; connectors never import application or engines; application imports core and engines only.
- No record value in logs, error texts or the journal; result files only as restricted artifacts under the interim storage rule.
- No live Salesforce call; contract tests use synthetic answers in the documented shape.
- No new library.
- Tests that must not change: all existing tests.

## Decisions made before starting

- Nothing is processed before upload-complete, so every failure before it ends with every row unprocessed and the job Failed, never Unknown.
- A job left running in Salesforce is never aborted because this app stopped waiting; it is resumed.
- Counts come from the downloaded files; if they do not add up to the expected rows the job ends Unknown, as INT-036 decided.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/bulk_ingest.py
- src/dataloaderpp/core/journal.py
- src/dataloaderpp/connectors/salesforce/bulk_ingest.py
- src/dataloaderpp/application/jobs/__init__.py
- src/dataloaderpp/application/jobs/bulk_ingest.py
- src/dataloaderpp/application/jobs/service.py
- src/dataloaderpp/cli/exit_codes.py
- tests/fixtures/bulk_ingest/README.md
- tests/fixtures/bulk_ingest/job-open.json
- tests/fixtures/bulk_ingest/job-complete.json
- tests/fixtures/bulk_ingest/success.csv
- tests/fixtures/bulk_ingest/failed.csv
- tests/fixtures/bulk_ingest/unprocessed.csv
- tests/unit/test_core_bulk_ingest.py
- tests/unit/test_bulk_ingest_client.py
- tests/unit/test_bulk_ingest_run.py
- tests/unit/test_job_service.py
- tests/security/test_bulk_ingest_no_values.py

## Departures

- `src/dataloaderpp/core/journal.py` and `application/jobs/service.py` (INT-036) gain the `submit_refused` reason and step; no state or transition changes.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_core_bulk_ingest.py | target from job properties; upload limits; policy and delays | module missing |
| tests/unit/test_bulk_ingest_client.py | create, upload, close, status, abort and results paths, methods and bodies; job must be Open; job ID checks; refusals, access denied, no answer, unreadable answers, result size cap | module missing |
| tests/unit/test_bulk_ingest_run.py | checks before sending; one submit only; each failure step and its ending; watch to complete, failed and aborted; timeout and lost status leave Running; resume; collection resumed without duplicates; counts and outcomes; logs | module missing |
| tests/unit/test_job_service.py | `submit_refused` from Submitting only | step missing |
| tests/security/test_bulk_ingest_no_values.py | no record value reaches logs, errors or the journal | module missing |
