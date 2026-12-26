# INT-127: Mark a lost Bulk job's rows as not sent

- **Release:** 0.5.0 (placed there Dec 19, 2026; built with INT-132 on a branch of its own until 0.4.0 is tagged)
- **SPEC IDs:** §9.3 (journal, unknown submissions), reconciliation
- **ADRs touched:** none
- **Size:** one day part-time
- **Status:** done on local checks Dec 22, 2026, on the local branch build/0.5.0-bulk-recovery; CI run owed (added Dec 19, 2026 from the Bulk API 2.0 parity review; Venkat: "Rest we can plan for 0.5 or 0.6"). Dec 22, 2026: Venkat picked it as the next item ("Lost Bulk job"), then, once reading the run showed a lost job never sends its rows, picked "Mark as not sent" over a Salesforce lookup
- **Mockup:** boards 33 and 34 on the mockup canvas, page "Find and keep watching (Dec 22)", and the CLI on board 36 (redrawn Dec 22 for "Mark as not sent")

## Why

If the app closes, crashes or loses the network while it starts a Bulk job, the journal shows the job as Unknown with no Salesforce job ID. The first plan was to look for that job at Salesforce. Reading the run showed it isn't needed: the Bulk run saves Salesforce's job ID in the journal (a committed SQLite write) before the upload starts, so a Bulk job with no saved ID never sent a row. At most Salesforce holds an empty Open job with no data, which processes nothing. So the app can say so itself and let the rows be retried at once, with no request to Salesforce.

## Scope

- `core/journal.py`: `never_uploaded(record)`: a Bulk ingest job with no Salesforce job ID that never reached Running, left Unknown (interrupted, no answer to the create, create refused) or Collecting after such an Unknown.
- `application/jobs/recovery.py` (new): `BulkRecovery.mark_not_sent` under the job's run lock: the rows rebuilt from the plan and checked against the bound payload, kept as the job's unprocessed file, the job ended with every row not sent. A split load (INT-119): a plan's job that stopped before its first part keeps every row; a part that stopped before its upload keeps its own rows, and the plan's job is finished from its parts once none of them is still at Salesforce. Nothing is sent and nothing is read from Salesforce.
- `bootstrap.py`: the port over the schema saved on this computer, as `BulkUploads` does.
- `ui/jobs_view.py`, `ui/jobs_page.py`: on the first open of a workspace, after recovery, each such job is marked as not sent; a banner above the list counts them, the row reads "Failed, rows not sent", and its card says why and offers Retry as any Failed job does.
- `cli/exit_codes.py`: `rows_may_have_gone` (3) for a job the journal can't prove never uploaded.
- `cli/commands/jobs.py`: `dlpp job resume <job>` marks such a job as not sent (shared with INT-132).

## Out of scope

- Looking the job up at Salesforce (`GET /jobs/ingest`, `dlpp job find`): dropped by Venkat's pick on Dec 22.
- REST Collections jobs: a request may have reached Salesforce, so an Unknown Collections job stays Unknown.
- Watching a reopened job that has its Salesforce job ID: INT-132.

## Constraints

- Only a job the journal proves never started its upload; anything else is refused and stays as it was.
- Read only: no request to Salesforce.
- The rows are rebuilt from the plan and must match the bound payload, as reconciliation requires.

## Decisions made before starting

- Venkat, Dec 22: "Mark as not sent" (no lookup at Salesforce).

## Files that change

- src/dataloaderpp/core/journal.py
- src/dataloaderpp/application/jobs/recovery.py
- src/dataloaderpp/bootstrap.py
- src/dataloaderpp/ui/jobs_view.py
- src/dataloaderpp/ui/jobs_page.py
- src/dataloaderpp/cli/commands/jobs.py
- src/dataloaderpp/cli/exit_codes.py
- tests/unit/test_bulk_not_sent.py
- tests/unit/test_bulk_keep_watching.py
- tests/unit/test_ui_jobs_recovery.py
- tests/gui/test_jobs_recovery_page.py
- tests/unit/test_cli_job_resume.py
- src/dataloaderpp/application/jobs/__init__.py
- src/dataloaderpp/application/jobs/bulk_ingest.py
- src/dataloaderpp/application/jobs/send.py
- src/dataloaderpp/core/preferences.py
- src/dataloaderpp/ui/app.py
- src/dataloaderpp/ui/settings_page.py
- src/dataloaderpp/ui/help/CLI_GUIDE.md
- src/dataloaderpp/ui/help/FEATURES.md

## Departures

- Built and committed together with INT-132 in one commit, since both change the same recovery service, Load page and `dlpp job resume`; the last eight files above are INT-132's, and the help pages are copies of docs/CLI_GUIDE.md and docs/FEATURES.md.
- The tests went in new files (test_bulk_not_sent.py, test_ui_jobs_recovery.py, test_jobs_recovery_page.py, test_cli_job_resume.py) rather than the existing view and CLI test files, to keep those files short.
- A job after the job ID is saved (before or during the upload, or before close) is not marked here: if Salesforce still has it Open, INT-132's watch aborts it with every row not sent. A crash test for each step covers both.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| test_bulk_not_sent.py | a crash at each step of a Bulk run (before create, after create, after the job ID is saved, mid-upload, after close); only the first two are marked not sent, and nothing is ever uploaded twice | no `mark_not_sent` |
| test_bulk_not_sent.py | the journal's write of the job ID is committed before the upload (a failing write means no upload); the journal's SQLite runs with full sync | no check |
| test_bulk_not_sent.py | a split load: before part 1, during part 2's start, a plan's job finished from its parts | no `mark_not_sent` |
| test_bulk_not_sent.py | a REST Collections job left Unknown stays Unknown | no refusal |
| test_ui_jobs_view.py | reopening shows the job Failed, "Not sent", with Retry | stays Unknown |

## Done when

- [x] A Bulk job lost before its upload ends with its rows marked not sent on reopen, from the Load page and the CLI, with nothing sent
- [ ] Full gate green (`bash scripts/check.sh`)
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
