# INT-036: Job journal and recovery

- **Release:** 0.4.0 (MVP loader)
- **SPEC IDs:** §11.2 (durable job state and cancellation), §11.4 (recovery), T-09 (duplicate writes after a crash or timeout), §18.2 (interim storage rule before DEC-04)
- **ADRs touched:** none
- **Size:** two days part-time, one commit for the code, one for the docs
- **Status:** in progress
- **Mockup:** none

## Why

A load that crashes or loses its connection halfway must never be sent twice. Before any adapter talks to Salesforce, every job needs a journal in the workspace that records what it is about to do, what Salesforce answered and how it ended. After a forced stop the app reads the journal and knows which jobs to keep watching and which ones it can no longer be sure about, and it never resubmits either.

## Scope

- `src/dataloaderpp/core/journal.py` (new):
  - `JobApi` (`rest_collections`, `bulk_ingest`), `JobReason` (why each step happened, such as `response_lost` or `interrupted`), `ResultKind` (`success`, `failure`, `unprocessed`).
  - `JobHeader` (job ID, plan ID and hash, approval ID, API, expected record count, created time) and `JobEvent` (sequence number, state, remote job ID, counts, reason, time): IDs, counts and times only.
  - `JobRecord`: the header plus its events in order; its current `Job` (the existing contract) is the fold of the events.
  - `outcome(expected, succeeded, failed, unprocessed)`: Succeeded when all expected are committed, Partial when some are, Failed when none are, Unknown when the counts do not add up to what was expected.
  - `RecoveryAction` and `recovery_action(state)`: keep monitoring a Running, CancelRequested or Collecting job; reconcile an Unknown one; nothing for the rest.
  - The `JobStore` port and errors with codes.
- `src/dataloaderpp/infrastructure/workspace/state_migrations.py`: V10 adds `jobs`, `job_events` and `job_results` to the workspace's `state.sqlite`, never deleted or updated.
- `src/dataloaderpp/infrastructure/workspace/store.py`: `FileWorkspaceStore` implements the port. An event whose sequence number is already taken is refused, so two processes cannot both move one job.
- `src/dataloaderpp/application/jobs/` (new): `JobService`:
  - `start` opens a job only for a plan that `PlanService.require_approved` clears.
  - `begin_submit` writes Submitting before any request goes out, and only from Approved: a job that ever left Approved is never submitted again.
  - `submitted`, `response_lost`, `request_cancel`, `cancel_uncertain`, `collecting` and `finish` follow the §11.2 diagram.
  - `store_result` keeps a success, failure or unprocessed file as a restricted workspace artifact under the interim storage rule (owner-only, client-scoped, removed by delete-on-close).
  - `recover` moves every job left in Submitting to Unknown and lists what to resume and what to reconcile.
  - Logs carry IDs, states, reasons and counts only.
- `src/dataloaderpp/cli/exit_codes.py`: the new error codes.

## Out of scope

- The adapters that call Salesforce (INT-037 REST Collections, INT-038 Bulk 2.0 ingest), which drive these steps.
- Matching results to rows, the error workbench and retry plans (INT-040). Partial and Failed jobs stay as they are here; a retry is always a new plan with its own approval.
- `dlpp run` and showing jobs in the terminal (INT-045) or the Jobs screen (INT-042).
- Full encryption at rest (DEC-04, before 1.0).
- Pre-update snapshots and compensating plans from §11.4 (V1).

## Constraints

- Core imports stdlib, Pydantic and core only; application imports core only.
- No record value, file name or query text in the journal, logs or errors. Result files exist only as restricted artifacts in the client's owner-only workspace folder.
- No automatic resubmit anywhere: a test proves that no step leads from Submitting, Running, Unknown or any end state back to a new submission.
- No new library. Synthetic data only. No Salesforce call.
- Tests that must not change: all existing tests.

## Decisions made before starting

- DEC-04 is deferred for the MVP with the §18.2 interim storage rule (Venkat, December 14, 2026: "Interim rule for MVP").
- The journal is append-only: each step is a new event row written in its own transaction before the next action, and the current state is the last event.
- A job is created from an approved plan, so it starts in Approved. Draft and Preflighted belong to the plan.
- Counts that do not add up end in Unknown, never in Succeeded.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/journal.py
- src/dataloaderpp/infrastructure/workspace/state_migrations.py
- src/dataloaderpp/infrastructure/workspace/store.py
- src/dataloaderpp/application/jobs/__init__.py
- src/dataloaderpp/application/jobs/service.py
- src/dataloaderpp/cli/exit_codes.py
- tests/unit/test_plan_store.py
- tests/unit/test_workspace_store.py
- tests/unit/test_core_journal.py
- tests/unit/test_job_store.py
- tests/unit/test_job_service.py
- tests/integration/__init__.py
- tests/integration/test_job_recovery.py
- tests/security/test_journal_no_values.py

## Departures

- `tests/unit/test_plan_store.py`: the schema check reads "at least 9" instead of "exactly 9", as the earlier migration tests do, because schema 10 adds the journal.
- `tests/unit/test_workspace_store.py`: the version-4 rewind also drops the three journal tables, as INT-033 did for plans and approvals.
- `src/dataloaderpp/application/jobs/service.py`: `store_result` reads the plan through `PlanService.show` to set the result artifact's parent to the plan's artifact, for lineage.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_core_journal.py | header and event contracts; fold to the current job; outcome rules; recovery actions; no path back to a submission | module missing |
| tests/unit/test_job_store.py | V10 tables; append-only; sequence clash refused; round trip; results linked | store methods missing |
| tests/unit/test_job_service.py | start needs a cleared plan; each §11.2 step; begin_submit only once; finish outcomes; result files restricted; recover; archived workspace; log | module missing |
| tests/integration/test_job_recovery.py | a process killed during Submitting and one killed while Running; a new process recovers Unknown and resume, and nothing is resubmitted | module missing |
| tests/security/test_journal_no_values.py | no record value reaches state, logs or errors | module missing |
