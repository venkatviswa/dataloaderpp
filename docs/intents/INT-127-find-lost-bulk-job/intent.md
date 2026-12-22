# INT-127: Find a lost Bulk job

- **Release:** 0.5.0 (placed there Dec 19, 2026; built with INT-132 on a branch of its own until 0.4.0 is tagged)
- **SPEC IDs:** §9.3 (journal, unknown submissions), reconciliation
- **ADRs touched:** none
- **Size:** one day part-time
- **Status:** planned (added Dec 19, 2026 from the Bulk API 2.0 parity review; Venkat: "Rest we can plan for 0.5 or 0.6"). Dec 22, 2026: Venkat picked it as the next item ("Lost Bulk job")
- **Mockup:** boards 33 and 34 on the mockup canvas, page "Find and keep watching (Dec 22)", and the CLI on board 36

## Why

If the app crashes or the network drops just after creating a job, the journal shows the submission as unknown. People need a way to find that job at Salesforce and pick up its results, instead of loading the rows twice.

## Scope

- `connectors/salesforce/bulk_ingest.py`: `list_jobs()` (`GET /jobs/ingest`, follow `nextRecordsUrl`, up to 1,000 per page).
- `application/jobs/bulk_ingest.py`: match an unknown submission by object, operation, created-by user and a time window around the journal entry; offer one match or a short list.
- `ui/jobs_view.py` and `cli/commands/jobs.py` (`dlpp job find <job>`): show the match and, on the user's pick, attach the Salesforce job ID and fetch results.

## Out of scope

- Watching a reopened job that already has its Salesforce job ID: INT-132, paired with this one on Dec 22, 2026.

## Constraints

- Never auto-attach when more than one job matches; the user picks.
- Read only at Salesforce.

## Decisions made before starting

- Time window: 15 minutes either side of the journal entry.

## Open questions

- Waiting on Venkat's look at boards 33, 34 and 36.

## Files that change

- src/dataloaderpp/connectors/salesforce/bulk_ingest.py
- src/dataloaderpp/application/jobs/bulk_ingest.py
- src/dataloaderpp/ui/jobs_view.py
- src/dataloaderpp/cli/commands/jobs.py
- tests/unit/test_bulk_ingest_client.py
- tests/unit/test_bulk_ingest_run.py
- tests/unit/test_cli_jobs.py

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| test_bulk_ingest_client.py | list_jobs follows two pages | no method |
| test_bulk_ingest_run.py | one job in the window attaches after the pick; two jobs give a list | no matching |

## Done when

- [ ] An unknown submission can be matched to its Salesforce job from the Jobs card and the CLI
- [ ] Full gate green (`bash scripts/check.sh`)
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
