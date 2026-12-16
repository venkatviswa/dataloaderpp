# INT-071: Bulk errors and retry on the Jobs page

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** §11.3, AC-10, AC-12, GUI-04
- **ADRs touched:** none
- **Size:** about half a day part-time
- **Status:** done (CI run owed)
- **Mockup:** 08 (Jobs), as redesigned in INT-064
- **Screen:** the Jobs page's error groups, records and Create retry table, for a Bulk API 2.0 job

## Why

The Dec 15 outside review of 19b96a9 (`docs/delivery/review-2026-12-15-execution.md`, finding 5, P1) found that the Jobs page gives errors and a retry table for REST Collections jobs only. A Bulk job shows a note that its upload must be rebuilt from the connected schema, so a failed Bulk load has no error groups and no retry in the window. The reconciliation service already takes the rebuilt target and upload (INT-040); nothing builds them for the page. Venkat asked for the review's findings to be built as intents once the existing set was done (Dec 15, 19:48Z), in this order (20:08Z, "Yes, that order").

## Scope

- `core/reconcile.py`: `ReconcileUploadChangedError` (code `reconcile_upload_changed`) for an upload rebuilt now that is not the one the job sent.
- `application/jobs/send.py`: `SendService.rebuild_bulk(workspace_id, job_id, describe_of, *, active_client)` rebuilds a Bulk job's target and upload from what its plan froze (the plan's mapping version, its table, its `load.` settings) with the same serialization as the send, and checks them against the payload the job bound right before its first request (INT-066): the target hash, the row identities in order and the hash of the uploaded bytes must all match, or it is refused. A Collections job, or a job that bound no payload, is refused. Nothing is sent and nothing is written.
- `ui/jobs_view.py`: the presenter takes an optional uploads port. For an ended Bulk job it rebuilds the target and upload through the port and reconciles with them, so the page shows error groups, the records list and counts from the reconciliation; Create retry table works for Bulk jobs as for Collections jobs. A refused rebuild shows its reason as the errors note.
- `scripts/ui_screenshots.py`: the Jobs scenes add an ended Bulk job and a `jobs-bulk-errors-<skin>` picture.
- `ui/app.py`: the uploads port reads the plan's target environment's describe from the schema saved on this computer, with no sign-in and no request (the send read and saved it).
- `cli/exit_codes.py`: the new error code maps to Refused.

## Out of scope

- `dlpp job errors` and `dlpp job retry` for Bulk jobs (the CLI still says a Bulk job needs its upload rebuilt). Same service call; a later intent if Venkat wants it.
- Reading the describe from the org when it is not saved on this computer (the page says to connect once).
- Reopen-and-keep-watching a Bulk job (backlog, Venkat's call before the 0.4.0 tag).

## Constraints

- No new library. Synthetic data only. No Salesforce call from the page; the uploads port reads the cache only.
- Logs carry IDs, counts and codes only. Tests that must not change: `tests/security/`.

## Decisions made before starting

- Venkat: "Some good feedback to break into intents. Once the existing set is done" (Dec 15, 19:48Z); "Yes, that order" (20:08Z).

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/reconcile.py
- src/dataloaderpp/application/jobs/send.py
- src/dataloaderpp/cli/exit_codes.py
- src/dataloaderpp/ui/jobs_view.py
- src/dataloaderpp/ui/app.py
- tests/unit/test_bulk_rebuild.py
- tests/unit/test_ui_jobs_view.py
- tests/gui/test_jobs_page.py
- tests/gui/test_app_quick_runner.py
- scripts/ui_screenshots.py

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_bulk_rebuild.py | a sent Bulk job's target and upload are rebuilt byte for byte and reconcile to its outcomes; a failed row makes a retry table; a changed upload, a Collections job and a job with no bound payload are refused | no `rebuild_bulk`, no `ReconcileUploadChangedError` |
| tests/unit/test_ui_jobs_view.py | an ended Bulk job shows error groups, records and counts from its reconciliation and can make a retry table; a refused rebuild shows its reason; with no uploads port the old note stays | a Bulk job shows only the note |
| tests/gui/test_jobs_page.py | Create retry table is enabled for a failed Bulk job and makes a table with no job | the button is disabled |
| tests/gui/test_app_quick_runner.py | the window's port describes from the saved schema of the plan's target; an environment never bound is refused | no `BulkUploads` (written with the port, after the red run) |

## Done when

- [x] An ended Bulk job shows its error groups and records on the Jobs page
- [x] Create retry table works for a Bulk job
- [x] A rebuilt upload that differs from what was sent is refused with a plain reason
- [x] Full gate green (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
