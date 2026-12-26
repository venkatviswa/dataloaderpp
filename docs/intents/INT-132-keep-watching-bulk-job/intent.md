# INT-132: Keep watching a Bulk job after the app is reopened

- **Release:** 0.5.0 (built with INT-127 on a branch of its own until 0.4.0 is tagged)
- **SPEC IDs:** GUI-04 (close and reopen during a job), §9.3 (journal), §11.3
- **ADRs touched:** none
- **Size:** one day part-time
- **Status:** done on local checks Dec 22, 2026, on the local branch build/0.5.0-bulk-recovery; CI run owed (Dec 22, 2026: Venkat picked "Lost Bulk job" as the next item, paired with this backlog item)
- **Mockup:** boards 35 and 36 on the mockup canvas, page "Find and keep watching (Dec 22)" (board 36 redrawn Dec 22 for "Mark as not sent")

## Why

Closing DataLoader++ never stops a Bulk job at Salesforce, and the Load page lists it again on reopen, but nothing watches it. People need to press one button, or let the app do it, so the job's results come in before Salesforce deletes them.

## Scope

- `ui/jobs_view.py`, `ui/jobs_page.py`: a recovered Running, Cancel requested or Collecting Bulk job shows as "Running at Salesforce, not watched" with a **Keep watching** button; a banner counts the jobs left at Salesforce.
- `application/jobs/recovery.py`: `BulkRecovery.keep_watching` runs the engine's `resume` from the page's worker under the run lock; for a split load it watches each part still at Salesforce and finishes the plan's job from its parts.
- `application/jobs/bulk_ingest.py`: `resume` aborts a job Salesforce still has Open (its upload never finished) and ends it with every row not sent. Nothing is sent again.
- `bootstrap.py`: `JobRecovery` opens the plan target's saved sign-in, which never opens a browser, and checks it against the bound org ID first; `keep_watching_on`.
- `core/preferences.py`, `ui/settings_page.py`: "Keep watching Bulk jobs when I reopen the app" (off by default); only when the sign-in works without a browser.
- `cli/commands/jobs.py`: `dlpp job resume <job>` (0 done, 1 failed, 20 partial, 21 unknown; 3 when another run holds the lock, for a REST Collections job or a part; 12 for another org). Shared with INT-127.

## Out of scope

- A job with no Salesforce job ID: INT-127 marks its rows not sent, since it never uploaded a row.
- Revoking or deleting job data at Salesforce (INT-128).

## Constraints

- Never sends rows again; `resume` only polls and downloads.
- A different org ID stops it, as everywhere.
- A job another run holds the run lock on is left alone.

## Decisions made before starting

- Automatic watching is off by default (design note, Dec 15).
- Design note: docs/planning/bulk-resume-on-reopen.md.

## Open questions

- None. Venkat approved boards 33 to 36 on Dec 22 ("Yes"), then picked "Mark as not sent" for INT-127.

## Files that change

- src/dataloaderpp/ui/jobs_view.py
- src/dataloaderpp/ui/jobs_page.py
- src/dataloaderpp/ui/app.py
- src/dataloaderpp/application/jobs/recovery.py
- src/dataloaderpp/application/jobs/bulk_ingest.py
- src/dataloaderpp/application/jobs/send.py
- src/dataloaderpp/bootstrap.py
- src/dataloaderpp/core/preferences.py
- src/dataloaderpp/ui/settings_page.py
- src/dataloaderpp/cli/commands/jobs.py
- tests/unit/test_bulk_keep_watching.py
- tests/unit/test_ui_jobs_recovery.py
- tests/gui/test_jobs_recovery_page.py
- tests/unit/test_cli_job_resume.py
- src/dataloaderpp/application/jobs/__init__.py
- src/dataloaderpp/cli/exit_codes.py
- src/dataloaderpp/core/journal.py
- tests/unit/test_bulk_not_sent.py
- src/dataloaderpp/ui/help/CLI_GUIDE.md
- src/dataloaderpp/ui/help/FEATURES.md

## Departures

- Built and committed together with INT-127 in one commit; exit_codes, journal and test_bulk_not_sent are INT-127's, and the help pages are copies of docs/CLI_GUIDE.md and docs/FEATURES.md.
- The card doesn't say when the job was last seen or how far it got: the journal keeps no progress, so there is nothing true to show.
- Keep watching is a secondary button, so Retry stays the page's one primary button.
- When the saved sign-in has run out, the card shows the reason and Keep watching stays on; there is no Sign in button on the card. Connecting the environment again from Environments, then Keep watching, finishes it.
- `dlpp job resume` exits like `dlpp run`: 1 for Failed as well as 0, 20 and 21.
- The tests went in new files rather than test_jobs_page.py, test_bulk_ingest_run.py and test_cli_jobs.py.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| test_bulk_keep_watching.py | a crash after close is watched to Succeeded with one create and one upload; a crash before or during the upload with Salesforce still Open is aborted with every row not sent; Collecting is collected; parts | no `keep_watching` |
| test_jobs_recovery_page.py | reopened: listed as not watched; Keep watching collects on the worker; the setting watches every left job, off watches none | no button |
| test_ui_jobs_recovery.py | the saved sign-in ran out: job stays listed with the reason and Keep watching | no reason shown |
| test_cli_job_resume.py | `dlpp job resume` watches a left job to Succeeded; a held run lock refuses with 3; another org gives 12 | no command |

## Done when

- [x] A reopened Bulk job can be watched to the end from the Load page and the CLI, with nothing sent again
- [ ] Full gate green (`bash scripts/check.sh`)
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
