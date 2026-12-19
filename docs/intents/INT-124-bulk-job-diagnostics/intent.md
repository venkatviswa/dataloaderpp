# INT-124: Show why a Bulk job failed or ran slowly

- **Release:** 0.4.0 (MVP loader)
- **SPEC IDs:** §9.3 (Bulk job status), §10 Jobs view, Load Advisor rules
- **ADRs touched:** none
- **Size:** one day part-time
- **Status:** planned (added Dec 19, 2026 from the Bulk API 2.0 parity review; Venkat: "Add all three")
- **Mockup:** small addition to the Jobs card (board 24 or 25 style)

## Why

When a Bulk job fails or crawls, people need the reason Salesforce gave and a plain next step, not only "Failed".

## Scope

- `connectors/salesforce/bulk_ingest.py` and `core/bulk_ingest.py`: parse `errorMessage`, `retries`, `totalProcessingTime`, `apiActiveProcessingTime`, `apexProcessingTime`, `jobType` and `concurrencyMode` from job info and keep them on the job record.
- Same for query jobs in `connectors/salesforce/bulk_query.py` (`errorMessage`, `retries`, `totalProcessingTime`).
- `ui/jobs_view.py`: show the error message and the times on the job card (and per part for a parted load).
- `cli/commands/jobs.py`: `dlpp job show` prints them.
- `core/advisor.py`: two hints. High retries (10 or more on ingest): "Salesforce retried this job's batches many times; try smaller parts or check for record locks." Apex time over half of processing time: "Most time went to triggers, flows or other automation on this object."
- `connectors/salesforce/transport.py`: send `Sforce-Call-Options: client=DataLoaderPP` on every call so admins can find the app's calls in event logs; log a `Warning` response header at warning level (for example a deprecated API version).

## Out of scope

- Changing part size automatically (the hint only suggests it).
- Lock-friendly ordering (INT-125, 0.5.0).

## Constraints

- Error messages from Salesforce can quote field values: show them to the user, but never write them to the app log outside the workspace (privacy rule).
- No new libraries.
- Tests that must not change: existing `parse_job` cases keep passing; new fields are optional.

## Decisions made before starting

- Fields missing from an older API version are shown as blank, never as zero.
- Client name is the fixed string DataLoaderPP, no version or user detail.

## Open questions

- None.

## Files that change

- src/dataloaderpp/connectors/salesforce/bulk_ingest.py
- src/dataloaderpp/connectors/salesforce/bulk_query.py
- src/dataloaderpp/connectors/salesforce/transport.py
- src/dataloaderpp/core/bulk_ingest.py
- src/dataloaderpp/core/advisor.py
- src/dataloaderpp/ui/jobs_view.py
- src/dataloaderpp/cli/commands/jobs.py
- tests/unit/test_bulk_ingest_client.py
- tests/unit/test_bulk_query_client.py
- tests/unit/test_salesforce_transport.py
- tests/unit/test_core_advisor.py
- tests/unit/test_cli_jobs.py

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| test_bulk_ingest_client.py | a Failed job's errorMessage and retries are parsed | fields dropped |
| test_core_advisor.py | 12 retries gives the smaller-parts hint; apex at 70% gives the automation hint | no rule |
| test_salesforce_transport.py | every request carries Sforce-Call-Options client=DataLoaderPP; a Warning header is logged | header absent |
| test_cli_jobs.py | `dlpp job show` prints error message and times | not printed |

## Done when

- [ ] A failed job shows Salesforce's error message on the Jobs card and in `dlpp job show`
- [ ] Both Advisor hints fire on fake job info and stay silent below their thresholds
- [ ] Full gate green (`bash scripts/check.sh`)
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
