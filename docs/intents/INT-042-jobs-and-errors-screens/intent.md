# INT-042: Jobs and Errors screens

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** §11.3, ENV-06, ENV-08, GUI-04
- **ADRs touched:** none
- **Size:** one day; one presenter, one page and two small service additions
- **Status:** in progress
- **Mockup:** docs/diagrams/mockups/08-jobs-errors.md (mockup 08, approved Dec 14)

## Why

After a load, the user needs one place that says what happened to every row: what was committed, what failed and why, what was never sent, and what nobody knows yet. From there they cancel a running job, make a retry table for the rows that are safe to send again, and look at failed rows' values only when they choose to. Mockup 08.

## Scope

- `ui/jobs_view.py` (Qt-free): `JobsPresenter` over the job, plan and reconcile services and the registry. Lists the workspace's jobs newest first, each with its title, environment and state in words and a symbol (never color alone). The detail of the selected job: state, API ("REST Collections" or "Bulk API 2.0", not all-or-nothing), the job's own plan target (client, org family, environment, production marked in words), org ID, short plan hash, who approved it and when; four counts (committed, failed, not sent, unknown) and one accounting line that adds them up to the planned rows; error groups by field and code with what each code usually means; the rows of a group; Cancel, Create retry table and Reveal values.
- Recovery when a workspace opens: `JobService.recover` once per workspace per window, so a job left Submitting by a closed app shows as Unknown, interrupted, and is never sent again.
- `ui/jobs_page.py`: the Jobs page laid out as mockup 08, with the note that closing the app does not stop jobs already sent; a timer refreshes the list while a job is live.
- `application/jobs/reconcile.py`: `reveal(workspace_id, job_id, rows, limit)` reads the chosen rows' values from the plan's table for this computer only, and logs the job ID and the row count, never a value.
- `engines/retry.py`: `read_rows(source, rows, limit)`: the chosen rows' columns and values, without the row-number column.
- `application/jobs/bulk_ingest.py`: a Bulk job whose journal says Cancel requested is aborted at Salesforce on the next status check, then watched until it ends and collected as usual.
- `ui/shell.py`, `ui/app.py`: the Jobs rail item opens the page; the composition root passes the loader's services.

## Out of scope

- `dlpp plan create` and `dlpp run`, and starting a job from the window (INT-045 part 2 and INT-044 Quick Load). Until one of them lands, jobs come from the services and tests.
- Errors and retry for a Bulk job: they need its upload rebuilt from the connected schema; the page says so, as `dlpp job errors` does.
- Cancelling a REST Collections job: it stays Submitting while its requests go out (seconds), and the journal allows a cancel only from Running.
- Open run folder and the status bar's workers and API call counts (no run folder or call counter exists yet; noted on the mockup).
- A run lock that stops recovery from touching a job another process is running: recorded in BACKLOG for the run step.

## Constraints

- No new library. No request to Salesforce from this page; nothing is sent again from here (§11.3, T-09).
- The detail always shows the job's own plan target; selecting another environment in the left panel never changes it (ENV-06, ENV-08).
- Error rows are shown without values until the user confirms Reveal; the log line for a reveal carries the job ID and a row count only.
- A retry makes a table, never a plan or a job; the page says the retry table needs a new plan and approval.
- Tests that must not change: `tests/unit/test_reconcile_service.py`, `tests/unit/test_bulk_ingest_run.py`. Assertions that may change, and why: `tests/gui/test_shell.py` and `tests/gui/test_ui_polish.py` where they expect Jobs to be a 0.4.0 placeholder.

## Decisions made before starting

- The job title is the operation and the environment alias ("Insert to Acme UAT"): the plan holds no object name.
- The mockup's Excluded tile is left out: the plan does not record rows excluded before it was made. Not sent (unprocessed) takes its place.
- Unknown is planned rows minus committed, failed and not sent; the accounting line says when rows still have no outcome.
- Reveal shows at most 200 rows of a group and asks once per job and window.
- The "what it usually means" words come from a small dictionary of common Salesforce codes; an unlisted code says to read the message in the failure file.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/jobs_view.py
- src/dataloaderpp/ui/jobs_page.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/app.py
- src/dataloaderpp/application/jobs/reconcile.py
- src/dataloaderpp/application/jobs/bulk_ingest.py
- src/dataloaderpp/application/jobs/__init__.py
- src/dataloaderpp/engines/retry.py
- tests/unit/test_ui_jobs_view.py
- tests/unit/test_job_reveal.py
- tests/unit/test_bulk_cancel.py
- tests/gui/test_jobs_page.py

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_job_reveal.py | reveal returns the chosen rows' values; the log has the count and no value; a job that has not ended is refused | `reveal` does not exist |
| tests/unit/test_bulk_cancel.py | Cancel requested while watching aborts once, then the job is collected; an abort that fails keeps watching | the runner never reads Cancel requested |
| tests/unit/test_ui_jobs_view.py | list order and state words; detail target from the job's plan; counts add up; error groups with meanings; retry table made and no new job; reopen turns Submitting into Unknown once | `jobs_view` does not exist |
| tests/gui/test_jobs_page.py | page matches mockup 08; cancel; retry; close and reopen with a single submit; tree selection does not retarget; reveal hidden until confirmed | the Jobs page is a placeholder |

## Done when

- [x] The Jobs rail item opens the Jobs page, laid out as mockup 08, in all four skins
- [x] GUI-04 flows pass through real widgets: cancel, retry, close and reopen during a job with no duplicate submission, tree selection never retargets an open job (ENV-08), and reveal is explicit and logged without values
- [x] Screenshots in `evidence/screenshots/` in Standard, Dark, High contrast and Glass
- [x] Full gate green apart from the offline dependency audit (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
