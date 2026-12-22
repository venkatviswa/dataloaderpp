# INT-132: Keep watching a Bulk job after the app is reopened

- **Release:** 0.5.0 (built with INT-127 on a branch of its own until 0.4.0 is tagged)
- **SPEC IDs:** GUI-04 (close and reopen during a job), §9.3 (journal), §11.3
- **ADRs touched:** none
- **Size:** one day part-time
- **Status:** planned (Dec 22, 2026: Venkat picked "Lost Bulk job" as the next item, paired with this backlog item)
- **Mockup:** boards 35 and 36 on the mockup canvas, page "Find and keep watching (Dec 22)"

## Why

Closing DataLoader++ never stops a Bulk job at Salesforce, and the Load page lists it again on reopen, but nothing watches it. People need to press one button, or let the app do it, so the job's results come in before Salesforce deletes them.

## Scope

- `ui/jobs_view.py`, `ui/jobs_page.py`: a recovered Running, Cancel requested or Collecting Bulk job shows as "Running at Salesforce, not watched" with when it was last seen and a **Keep watching** button; how long Salesforce keeps the results once the job finishes.
- `application/jobs/bulk_ingest.py`: `resume` runs from the page's worker under the run lock; the target's sign-in is checked against the bound org ID first. Nothing is sent again.
- `core/preferences.py`, `ui/settings_page.py`: "Keep watching Bulk jobs when I reopen the app" (off by default); only when the sign-in works without a browser.
- `cli/commands/jobs.py`: `dlpp job resume <job>` (0 done, 20 partial, 21 unknown; 3 when another run holds the lock).

## Out of scope

- Finding a job that has no Salesforce job ID (INT-127).
- Revoking or deleting job data at Salesforce (INT-128).

## Constraints

- Never sends rows again; `resume` only polls and downloads.
- A different org ID stops it, as everywhere.
- A job another run holds the run lock on is left alone.

## Decisions made before starting

- Automatic watching is off by default (design note, Dec 15).
- Design note: docs/planning/bulk-resume-on-reopen.md.

## Open questions

- Waiting on Venkat's look at boards 35 and 36.

## Files that change

- src/dataloaderpp/ui/jobs_view.py
- src/dataloaderpp/ui/jobs_page.py
- src/dataloaderpp/application/jobs/bulk_ingest.py
- src/dataloaderpp/core/preferences.py
- src/dataloaderpp/ui/settings_page.py
- src/dataloaderpp/cli/commands/jobs.py
- tests/gui/test_jobs_page.py
- tests/unit/test_bulk_ingest_run.py
- tests/unit/test_cli_jobs.py

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| test_jobs_page.py | close the window while a fake Bulk job polls, open a new one: listed as not watched; Keep watching collects; one create-job and one upload | no button |
| test_jobs_page.py | refresh token refused on reopen: job stays listed, page asks to sign in | no sign-in prompt |
| test_cli_jobs.py | `dlpp job resume` collects a Running job; a held run lock refuses with 3 | no command |

## Done when

- [ ] A reopened Bulk job can be watched to the end from the Load page and the CLI, with nothing sent again
- [ ] Full gate green (`bash scripts/check.sh`)
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
