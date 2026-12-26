# INT-128: Delete job data at Salesforce after results are kept

- **Release:** 0.6.0 (privacy studio; was 0.5.0 until the Dec 25, 2026 release order, Venkat)
- **SPEC IDs:** privacy rules (minimise data left outside the workspace)
- **ADRs touched:** none
- **Size:** half a day part-time
- **Status:** load side done (local, Dec 26, 2026); query side and the Settings line open (see Departures). Added Dec 19, 2026 from the Bulk API 2.0 parity review; Venkat: "Rest we can plan for 0.5 or 0.6"
- **Mockup:** one setting line in Settings and in Load settings

## Why

Salesforce keeps a Bulk job's uploaded data and result files for seven days. Privacy-minded users want that copy gone as soon as the app has saved the results.

## Scope

- `connectors/salesforce/bulk_ingest.py`: `delete_job()` (`DELETE /jobs/ingest/{id}`, allowed in UploadComplete, JobComplete, Aborted, Failed).
- `connectors/salesforce/bulk_query.py`: `delete_job()` for query jobs.
- `application/jobs/bulk_ingest.py` and `application/bulk_query/service.py`: when the setting is on, delete after results are saved and reconciled; record the deletion in the journal.
- Settings: "Delete job data at Salesforce after results are saved" (off by default; on by default in strict privacy mode).

## Out of scope

- Deleting records (that is a load operation).

## Constraints

- Delete only after the result files are on disk and reconciled.
- A failed delete is a warning, not a load failure.

## Decisions made before starting

- Off by default, on in strict privacy mode.

## Open questions

- None.

## Files that change

- src/dataloaderpp/connectors/salesforce/bulk_ingest.py
- src/dataloaderpp/connectors/salesforce/bulk_query.py
- src/dataloaderpp/application/jobs/bulk_ingest.py
- src/dataloaderpp/application/bulk_query/service.py
- src/dataloaderpp/core/load_settings.py
- tests/unit/test_bulk_ingest_client.py
- tests/unit/test_bulk_ingest_run.py
- tests/unit/test_bulk_query_service.py

## Departures

- **Query jobs are not deleted.** `tests/security/test_bulk_query_read_only.py` holds the
  Bulk query adapter to create, read and abort, and asserts it never sends DELETE. Adding
  `delete_job()` there means changing a security test, which waits on Venkat's word.
- **The deletion is not a journal row.** A journal row needs a workspace state migration;
  the run result carries `remote_deleted` (True, False after a failed delete, None when not
  asked) and the log has `bulk_ingest.deleted_at_salesforce` or
  `bulk_ingest.delete_failed` with the reason code. A journal row can follow when the Jobs
  page shows it.
- **The setting is a preference, not a load setting.** Load settings go into the plan hash,
  so a new one would change every plan's hash; `jobs.delete_job_data` in
  `preferences.toml` (`DLPP_JOBS_DELETE_JOB_DATA`) changes nothing about what is loaded.
  The Settings page line waits on a mockup board.

## What was built

- `BulkIngestClient.delete` sends `DELETE /jobs/ingest/{id}` (204), with the job ID
  checked first and refusals carrying only the status and code.
- `BulkIngestRun(delete_after=)` deletes the job after the three result files are kept and
  the journal has the counts, on the first run or on a resume; a job aborted before it ran
  is deleted once Salesforce says Aborted or Failed; a job whose abort failed, or that was
  never created, is not touched. A failed delete is a warning and the run's outcome stands.
- `SendService(delete_job_data=)`, built in `bootstrap.load_services`: on when
  `jobs.delete_job_data` is on or the workspace is strict (a strict workspace deletes
  whatever the setting says). Split loads (parts) delete each part.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| test_bulk_ingest_run.py | with the setting on, DELETE is sent after reconcile, never before | no delete |
| test_bulk_ingest_run.py | a 404 on delete is a warning; the run still succeeds | no delete |

## Done when

- [x] With the setting on, ingest jobs are deleted at Salesforce after results are saved (query jobs: see Departures)
- [ ] Full gate green (`bash scripts/check.sh`)
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
