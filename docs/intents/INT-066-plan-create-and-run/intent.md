# INT-066: Plan create and run: sending rows

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** CLI-05, CLI-07, AC-32, §9.3, §11.2, LDS-05, QL-03; with INT-070 folded in: AC-06, AC-07, AC-11, AC-24
- **ADRs touched:** none
- **Size:** about two days part-time; kept as one intent at Venkat's ask ("Start sending rows now", Dec 15)
- **Status:** done (CI run owed)
- **Mockup:** none
- **Screen:** no new drawing; the Quick Load page's Run button already exists (INT-044 part 2)

## Why

Every gate before a write is built, but nothing turns an approved plan into Salesforce requests yet. This makes `dlpp plan create`, `dlpp run` and the Quick Load window's Run actually send the rows, through the journal that never sends a job twice.

## Scope

- `application/jobs/send.py`: `SendService` turns a started job into requests and runs it. It finds the plan's mapping by its frozen SHA-256, the table by the plan's artifact, the load settings and the frozen route from the plan's settings, serializes with `engines/serialization.py`, and runs `CollectionsRun` or `BulkIngestRun` with the sinks it is given. It holds the job's run lock for the whole run. `SendResult` gives counts and one line for the person.
- `core/journal.py`: `RunLocks` port and `JobRunningError` (exit 3). `JobService` takes the locks: `running(...)` holds a job's lock, and `recover` leaves alone any job whose lock another run holds (BACKLOG row "Run lock for a running job").
- `infrastructure/workspace/run_lock.py`: `FileRunLocks`, one owner-only lock file per job under the workspace's `locks/` folder, held with the operating system's own file lock (`fcntl` on macOS and Linux, `msvcrt` on Windows). The lock goes when the process ends, so a crash never leaves a job locked.
- `application/quick_load/service.py`: `check` takes an optional preferred API, passed to the router (for `dlpp plan create --api`).
- `bootstrap.py`: `open_connected_load` gives the connected reads plus the two write clients (`CollectionsClient`, `BulkIngestClient`) over the same verified session; `load_services` builds `JobService` with `FileRunLocks`.
- `cli/commands/plans.py`: `dlpp plan create` (workspace and scope, `--table`, `--mapping` file, environment, `--api`): connects, checks the org, runs the same checks as Quick Load (mapping, validation, route, budget, advice) and freezes the plan only when nothing blocks. It prints the plan ID, hash and the phrase that approves it. It never approves.
- `cli/commands/runs.py`: `dlpp run PLAN` connects, rebuilds the plan request from the binding the session holds now, starts the job (refused unless an approval covers the plan and the request still matches), then sends it. Exit 0 succeeded, 1 failed, 20 partial, 21 unknown outcome; 14 when no approval covers the plan. No option approves.
- `ui/app.py`: the Quick Load window gets a runner over the same `SendService`, so Run sends. It signs in to the plan's target and rebuilds the plan request from that sign-in (`request_now`), as `dlpp run` does.
- `core/plans.py`: `request_now(plan, org_id, binding_id, profile_id, api_version)` rebuilds the plan request from what the session holds now, so the plan hash is compared with the org about to be written to.
- One approval starts one job: `JobService.start` refuses a second job on an approval that already started one (`ApprovalUsedError`, exit 14); approving again is the way to load the same plan again.
- Final checks just before sending (INT-070, folded in at Venkat's pick on Dec 15, "Yes, that order"). Inside the run lock, before the first request: `PlanService.require_approved` runs again with the request rebuilt from the session (identity, binding, environment still read-write, plan hash, an approval that covers it); the job's plan hash must equal the plan's; the artifact's bytes are hashed again by the store and must still give the plan's checksum; then the exact requests are built and bound to the job as its payload (`JobPayload`: artifact hash, target hash, row count, hash of the row identities in order, hash of every request body). The payload lives in a new append-only table `job_sends` (state schema 11). A job binds one payload; a later send must build the same one, or it is refused with `payload_changed` (exit 14) and nothing is sent.

## Out of scope

- Delete and hard delete: not a write in this release (the Collections and Bulk targets refuse them).
- A Bulk load that needs more than one Bulk job (over 150 million characters or the records-per-job setting): refused before anything is sent, in words; splitting one approved plan into several jobs is backlog.
- Resuming a Bulk job from `dlpp run` after the wait ran out: the job stays Running and the Jobs page or a later intent resumes it.
- Any live Salesforce call in tests. Venkat's own end-to-end run is INT-046.

## Constraints

- Nothing is sent before `begin_submit` is written, and a job is never sent twice (§11.2, T-09); the run lock is extra and never replaces that rule.
- No new library: file locks use the standard library only.
- Synthetic data only; no org ID, user, username or instance address in committed files.
- Logs and terminal output carry IDs, counts and codes, never record values (CLI-08).
- Tests that must not change: the INT-036 to INT-038 runner and journal tests, the INT-044 Quick Load tests. Assertions that may change, and why: the Quick Load page's "no runner" checks, since the app now gives it one.

## Decisions made before starting

- The plan's mapping is found among the workspace's saved mapping versions by its SHA-256; none found refuses (the mapping changed after the plan was frozen).
- `dlpp run` uses the plan's frozen route; it never re-routes.
- The run lock is per job, not per workspace, so two different jobs can run side by side.
- `dlpp plan create` freezes only when the Quick Load check is ready, so the CLI and the window refuse the same plans.

## Open questions

- [x] Build now or after the Windows fixes? Venkat, Dec 15: "Start sending rows now".

## Files that change

- src/dataloaderpp/application/jobs/send.py
- src/dataloaderpp/application/jobs/__init__.py
- src/dataloaderpp/application/jobs/service.py
- src/dataloaderpp/application/quick_load/service.py
- src/dataloaderpp/core/journal.py
- src/dataloaderpp/infrastructure/workspace/run_lock.py
- src/dataloaderpp/infrastructure/workspace/__init__.py
- src/dataloaderpp/bootstrap.py
- src/dataloaderpp/cli/commands/plans.py
- src/dataloaderpp/cli/commands/runs.py
- src/dataloaderpp/cli/main.py
- src/dataloaderpp/cli/exit_codes.py
- src/dataloaderpp/ui/app.py
- tests/unit/test_send_service.py
- tests/unit/test_run_lock.py
- tests/unit/test_cli_plan_create_and_run.py
- src/dataloaderpp/core/plans.py
- src/dataloaderpp/infrastructure/workspace/state_migrations.py
- src/dataloaderpp/infrastructure/workspace/store.py
- tests/unit/test_job_service.py
- tests/unit/test_job_store.py
- tests/unit/test_reconcile_service.py
- tests/unit/test_workspace_store.py
- tests/gui/test_app_quick_runner.py

## Departures

- `--mapping` takes a mapping file (CLI-15), not a saved mapping and `--version`. The file is saved in the workspace as its next version when it changed, so the plan's mapping hash always names a saved version.
- The runner test lives in `tests/gui/test_app_quick_runner.py`, since `ui/app.py` imports PySide6 and unit tests must not.
- `tests/unit/test_quick_load_service.py` did not change; its setup is reused by the send tests.
- INT-070 (final checks just before sending) is built here instead of as its own intent, at Venkat's pick. Its ledger row is marked folded into INT-066.
- One approval starts one job (`ApprovalUsedError`). Older job, reconcile and Jobs page tests that started several jobs on one approval now approve again before each later start; their assertions did not change.
- The migration 5 test also drops the new `job_sends` table when it rebuilds an old state file.
- The payload table is named `job_sends` and its body hash `requests_sha256`: the state safety test refuses any column named like a payload or value, and that test is never weakened.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_send_service.py | an approved Collections job sends every row once and ends Succeeded; a Bulk job creates, uploads, closes and collects; a second send refuses; a changed mapping, a delete plan and a Bulk load over one job refuse before anything is sent | ImportError: no `SendService` |
| tests/unit/test_run_lock.py | a held lock refuses a second holder, in this process and in another; recovery leaves a locked Submitting job alone and marks an unlocked one Unknown; the lock goes when its holder ends | ImportError: no `FileRunLocks` |
| tests/unit/test_cli_plan_create_and_run.py | `plan create` freezes a ready plan and prints its phrase, refuses a blocked check; `run` exits 14 without an approval, 0 after one, 20 on a partial, 21 on an unknown outcome; no option approves | No such command `create` / `run` |
| tests/gui/test_app_quick_runner.py | the app's Quick Load presenter has a runner, and the runner rebuilds the request from the sign-in and sends through `SendService` | `has_runner` is False |
| tests/unit/test_send_service.py (final checks) | the payload is bound before the first request; a request rebuilt differently now, changed artifact bytes, or a payload that differs from the bound one is refused with nothing sent and the job left Approved; a payload binds only to an Approved job | ImportError: no `SendService` / `JobPayload` |
| tests/unit/test_job_store.py (schema 11) | the payload table's columns; a payload round-trips and binds once; a payload for a missing job is refused; payload rows are never deleted or updated | ImportError: no `JobPayload` |
| tests/unit/test_job_service.py | one approval starts one job | no `ApprovalUsedError` |

## Done when

- [x] An approved plan's rows go out once through Collections or Bulk 2.0 with fake sinks, and the journal ends in the right state for succeeded, partial, failed and unknown
- [x] `dlpp plan create` and `dlpp run` work end to end against fakes, with the documented exit codes
- [x] Recovery never marks a job Unknown while another process runs it
- [x] The Quick Load window's Run sends through the same service
- [x] Final checks inside the run lock refuse a changed request, changed artifact bytes or a changed payload with nothing sent
- [x] Full gate green (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
