# INT-124: Show why a Bulk job failed or ran slowly

- **Release:** 0.4.0 (MVP loader)
- **SPEC IDs:** §9.3 (Bulk job status), §10 Jobs view, Load Advisor rules
- **ADRs touched:** none
- **Size:** one day part-time
- **Status:** in progress (added Dec 19, 2026 from the Bulk API 2.0 parity review; Venkat: "Add all three"). Dec 20: everything but the Jobs card is built and tested; the card waits on its board.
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

## Decisions made while building

- Salesforce's message can quote a field value, and the workspace state and the log hold none (ENC-06), so the message is kept only as a restricted workspace file (`job-message/1`), stored in the same commit as its job's diagnosis row. The row holds numbers, fixed words and that file's ID.
- Each job keeps the first diagnosis a run reads (state table `job_diagnoses`, V13, never updated or deleted). A resumed run that reads the job again changes nothing.
- `dlpp job show` prints retries, times and the hints, and says a message was left without printing it, like CLI-08's rule that the offline CLI prints no record value (the same rule `test_job_output_holds_no_record_value` holds for row errors). `--json` gives the numbers, `has_message` and the hints, never the file ID.
- A message is cut to 2,000 characters with control characters and runs of spaces made one space, and is kept out of the job's repr.
- A field that is not a whole number of 0 or more (or is true/false) reads as not said. Job type and concurrency mode must be one plain word.
- A caller that sets its own `Sforce-Call-Options` keeps it. A `Warning` header is logged with the path before any `?` and at most 300 printable characters.

## Open questions

- Should `dlpp job show` print Salesforce's message in full? I suggest no: the Jobs card shows it, and the command says one was left. Asked with the Jobs card board.

## Files that change

- src/dataloaderpp/connectors/salesforce/bulk_ingest.py
- src/dataloaderpp/connectors/salesforce/bulk_query.py
- src/dataloaderpp/connectors/salesforce/transport.py
- src/dataloaderpp/core/bulk_ingest.py
- src/dataloaderpp/core/advisor.py
- src/dataloaderpp/ui/jobs_view.py (with the board)
- src/dataloaderpp/cli/commands/jobs.py
- src/dataloaderpp/core/journal.py
- src/dataloaderpp/core/bulk_query.py
- src/dataloaderpp/application/jobs/service.py
- src/dataloaderpp/application/jobs/bulk_ingest.py
- src/dataloaderpp/infrastructure/workspace/state_migrations.py
- src/dataloaderpp/infrastructure/workspace/store.py
- tests/unit/test_bulk_ingest_client.py
- tests/unit/test_bulk_query_client.py
- tests/unit/test_salesforce_transport.py
- tests/unit/test_core_advisor.py
- tests/unit/test_cli_jobs.py
- tests/unit/test_bulk_ingest_run.py
- tests/unit/test_reconcile_service.py (its `bulk_job` helper takes the job Salesforce ends with)
- tests/security/test_job_diagnosis_no_values.py
- tests/unit/test_job_store.py
- tests/unit/test_workspace_store.py (its version-4 rebuild also drops the new table)

## Departures

- The scope said "keep them on the job record". The numbers go in their own state table, because the journal tables are never updated and a diagnosis arrives after the job's events; the message goes in a restricted file, not in any record.
- `dlpp job show` doesn't print the message itself (see the open question).
- `src/dataloaderpp/ui/help/CLI_GUIDE.md`: the bundled copy of the CLI guide, refreshed with `scripts/copy_help_docs.py` after the `job show` paragraph.
- `tests/unit/test_reconcile_service.py`: its fake Bulk job helper takes the ended job, so the run can record a diagnosis.
- `tests/unit/test_workspace_store.py`: the schema 5 migration test rebuilds a v4 store and now drops the new `job_diagnoses` table too.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| test_bulk_ingest_client.py | a Failed job's errorMessage and retries are parsed | fields dropped |
| test_core_advisor.py | 12 retries gives the smaller-parts hint; apex at 70% gives the automation hint | no rule |
| test_salesforce_transport.py | every request carries Sforce-Call-Options client=DataLoaderPP; a Warning header is logged | header absent |
| test_cli_jobs.py | `dlpp job show` prints retries, times, hints and that a message was left, never the message | not printed |
| test_bulk_query_client.py | a failed query job keeps message, retries and time | fields dropped |
| test_bulk_ingest_run.py | a finished run keeps its diagnosis; a blank one stays blank; the first one wins | no diagnosis |
| tests/security/test_job_diagnosis_no_values.py | a message quoting synthetic values reaches only the restricted file | name missing |

## Done when

- [ ] A failed job shows Salesforce's error message on the Jobs card and in `dlpp job show`
- [x] Both Advisor hints fire on fake job info and stay silent below their thresholds
- [ ] Full gate green (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
