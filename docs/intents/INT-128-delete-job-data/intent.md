# INT-128: Delete job data at Salesforce after results are kept

- **Release:** 0.6.0 (privacy studio; was 0.5.0 until the Dec 25, 2026 release order, Venkat)
- **SPEC IDs:** privacy rules (minimise data left outside the workspace)
- **ADRs touched:** none
- **Size:** half a day part-time
- **Status:** planned (added Dec 19, 2026 from the Bulk API 2.0 parity review; Venkat: "Rest we can plan for 0.5 or 0.6")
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

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| test_bulk_ingest_run.py | with the setting on, DELETE is sent after reconcile, never before | no delete |
| test_bulk_ingest_run.py | a 404 on delete is a warning; the run still succeeds | no delete |

## Done when

- [ ] With the setting on, ingest and query jobs are deleted at Salesforce after results are saved
- [ ] Full gate green (`bash scripts/check.sh`)
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
