# INT-042 design

## Problem

SPEC §11.3 needs a Jobs screen and an Errors screen (mockup 08): every job in the workspace with its state, the selected job's target, plan hash, approval and row accounting, errors grouped by code with what each usually means, and a way to build a retry table. GUI-04 needs a job to survive the app closing: reopening shows what happened and never sends anything again. ENV-06 says a running job is never retargeted by the tree selection. ENV-08 says error rows are logged without field values. No runner is wired to the window yet (`dlpp run` and starting a job from the app come later), so the screen reads journals that the job services write.

## Options considered

| Option | For | Against |
|---|---|---|
| Poll Salesforce from the page for live counts | Fresh numbers | A network call from the UI; jobs run in another process later |
| Read the job journal on a 5 second timer while live jobs exist | Works across processes; no network from the UI | Counts lag by up to 5 seconds |
| Cancel by calling Bulk abort from the page | Immediate | The page would need the connection; a second process could also be watching |
| Cancel by writing Cancel requested to the journal; the Bulk runner aborts on its next poll | One writer talks to Salesforce; survives a restart | Takes one poll interval |
| Show error rows with their values | Easier to fix | Breaks ENV-08 and puts client data on screen by default |
| Show row numbers; reveal values only on confirm, at most 200, read from the plan table on this computer | Values stay local and are opt-in | One more click |

## Chosen approach

- `ui.jobs_view.JobsPresenter` is Qt-free. On the first look at a workspace it runs recovery once, so a job interrupted by a closed app shows as "? Unknown, app closed mid-job" and nothing is sent again. Unknown rows are planned minus every row with a known outcome.
- `ui.jobs_page.JobsPage` follows mockup 08: the job list with a filter (All, Live, Needs a look, Done), the header (title "{Operation} to {alias}", state, API, target path with a Production or Sandbox badge, org ID, short plan hash, who approved it and where), five tiles (Rows in plan, Committed, Failed, Not sent, Unknown) with the accounting line, the error table and its meaning line, the row table, and Create retry table. The mockup's Excluded tile became Not sent, because excluded rows never reach a plan.
- Cancel shows only for a Running Bulk job. It writes Cancel requested; `BulkIngest` checks the journal on each poll, aborts once and keeps collecting results, and `resume` now accepts a job whose cancel was asked.
- Reveal asks once per job per window, reads at most 200 rows of the plan table through `engines.retry.read_rows`, and logs `reconcile.revealed` with counts only.
- The refresh timer runs only while the page is visible and stops when it hides or closes.
- The header's Activity button counts live jobs and opens Jobs.

## Interfaces

- `application.jobs.reconcile.Reconciler.reveal(workspace_id, job_id, rows, *, limit=REVEAL_LIMIT, active_client) -> RevealedRows`; `RevealedRows(columns, rows, more)`; `REVEAL_LIMIT = 200`.
- `engines.retry.read_rows(source, rows, *, limit) -> (columns, ((row, values), ...), more)`.
- `BulkIngest.run` and `resume` honour Cancel requested.
- `ui.jobs_view.JobsPresenter(jobs, plans, reconciler, registry)` with `show_workspace`, `refresh`, `select`, `cancel`, `create_retry`, `needs_reveal_confirm`, `reveal`, `live_count`.
- `ui.jobs_page.JobsPage(presenter)`, signals `message(str)` and `liveChanged(int)`; `MainWindow(..., jobs=JobsPresenter | None)`.

## Risks and how the tests cover them

- Sending twice after a restart: `test_close_and_reopen_during_a_job_sends_nothing_again` and the presenter's recovery tests.
- A cancel that never reaches Salesforce, or aborts twice: `tests/unit/test_bulk_cancel.py`.
- Values leaking: `test_reveal_is_hidden_until_confirmed_and_logged_without_values` and `tests/unit/test_job_reveal.py` read the JSON log.
- The tree retargeting an open job: `test_the_tree_selection_never_retargets_an_open_job`.
- A timer reading a closed store: `test_the_refresh_timer_runs_only_while_the_page_is_on_screen`.
- Recovery marking a job Unknown while another process runs it: not covered yet. The run step needs a run lock (BACKLOG).
