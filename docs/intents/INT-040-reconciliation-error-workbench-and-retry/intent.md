# INT-040: Reconciliation, error workbench and retry

- **Release:** 0.4.0 (MVP loader)
- **SPEC IDs:** §11.3 (result lineage and error workbench), §11.4 (verification), AC-12 (correct and retry a confirmed failure), T-09 (no blind replay)
- **ADRs touched:** none
- **Size:** two days part-time, one commit for the code, one for the docs
- **Status:** in progress
- **Mockup:** none

## Why

After a load the user needs one answer per input row: saved (with its record ID), failed and why, rolled back, never sent, or unknown. From that they need the errors grouped so they can fix them, and a retry that sends only the rows that are certainly not in Salesforce, through a new plan they approve again.

## Scope

- `src/dataloaderpp/core/reconcile.py` (new):
  - `RowOutcome` (committed, failed, rolled_back, unprocessed, unknown) and `RowResult` (input row, outcome, record ID, error codes and fields, and whether the row was ambiguous).
  - `Reconciliation`: one result per planned row, checked to cover every row exactly once, with counts and the number of Salesforce result rows that matched no input row.
  - `reconcile_collections(rows, success, failure, unprocessed)`: reads INT-037's own result files, which carry the input row number.
  - `reconcile_bulk(target, upload, success, failure, unprocessed)`: matches Salesforce's Bulk result rows to input rows by a key the operation supports, never by order (§11.3): the record ID (first 15 characters) for update, the external ID value for upsert, and every uploaded value of the row for insert. Input rows that share a key are ambiguous: they become unknown and are never retried. An input row with no matching result row is unknown; a result row with no matching input row is counted, never assigned. Error codes and fields are read from `sf__Error`.
  - `group_errors(reconciliation)`: failed and rolled-back rows grouped by field and error code, with counts and the first row numbers (no values).
  - `retry_rows(reconciliation, codes=None)`: the rows that are safe to send again (failed, rolled back or never sent; optionally only failures with the chosen codes) and the rows held back with the reason (saved, unknown, ambiguous).
- `src/dataloaderpp/engines/retry.py` (new): `table_rows(table)` reads a table's input row numbers; `select_rows(source, target, rows)` writes a table with only those rows, keeping their input row numbers.
- `src/dataloaderpp/application/jobs/reconcile.py` (new): `ReconcileService`:
  - `reconcile(ws, job_id, *, target=None, upload=None)`: the job must have ended (Succeeded, Partial, Failed or Unknown). For a Bulk job the caller passes the target and the upload rebuilt from the same frozen plan; its rows must be the plan table's rows. Reads the job's result files and returns the `Reconciliation`.
  - `errors(...)`: the error groups for that job.
  - `create_retry(ws, job_id, *, codes=None, target=None, upload=None)`: a new restricted table artifact (parent: the plan's table, step `retry/1`) holding only the safe rows. The user can correct it with a recipe (INT-016) and then makes and approves a new plan for it (INT-033): nothing is sent from here, and the plan's checks, including the privacy gate when it lands in 0.5.0, run again on the new bytes.
  - Logs carry IDs, outcomes, counts and error codes only.
- `src/dataloaderpp/application/transforms/service.py`: `is_table` also accepts the `retry/` step, so plans, recipes, profiling and exports take a retry table.
- `src/dataloaderpp/cli/exit_codes.py`: the new error codes.

## Out of scope

- The Jobs and Errors screens (INT-042) and `dlpp` commands for this (INT-045).
- Correction previews beyond what recipes and transforms already show (INT-016, INT-018).
- Pre-update snapshots and compensating plans (§11.4, V1); verification against live org data (needs the sign-in, INT-021).
- Plans split across several Bulk jobs (backlog).

## Constraints

- Core imports stdlib, Pydantic and core only; engines never import application; application imports core and engines only.
- No record value in logs, error texts or the journal. Reconciliation results and error groups carry row numbers, record IDs, codes and field names only.
- Never retry a row whose outcome is not certain (§11.3, T-09).
- No new library.
- Tests that must not change: all existing tests.

## Decisions made before starting

- Bulk results are matched by key, not by order, because Salesforce does not promise Bulk result order. For insert there is no key Salesforce returns, so the whole uploaded row is the key; identical rows are reported as ambiguous and held back.
- The reconciliation is computed on demand from the stored result files and the rebuilt upload; it is not stored. The result files stay the source of truth.
- A retry makes a table, not a plan or a job: the user corrects it and approves a new plan, so AC-12's "new version approved" and the plan checks happen in the existing flow.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/reconcile.py
- src/dataloaderpp/engines/retry.py
- src/dataloaderpp/application/jobs/__init__.py
- src/dataloaderpp/application/jobs/reconcile.py
- src/dataloaderpp/application/transforms/service.py
- src/dataloaderpp/cli/exit_codes.py
- tests/unit/test_core_reconcile.py
- tests/unit/test_engine_retry.py
- tests/unit/test_reconcile_service.py
- tests/security/test_reconcile_no_values.py

## Departures

- `src/dataloaderpp/application/transforms/service.py` (INT-015): `is_table` accepts the `retry/` step; nothing else changes.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_core_reconcile.py | Collections files to row outcomes; Bulk matching by Id, external ID and whole row; ambiguous and unmatched rows; missing rows unknown; `sf__Error` codes and fields; every row once; error groups; retry selection and codes | module missing |
| tests/unit/test_engine_retry.py | read input row numbers; select rows keeping them | module missing |
| tests/unit/test_reconcile_service.py | job must have ended; Bulk needs a matching upload; reconcile a Collections and a Bulk job from their stored files; error groups; retry table holds only safe rows, is a table plans accept, and a new plan for it needs approval | module missing |
| tests/security/test_reconcile_no_values.py | no record value in logs, errors or reconciliation results | module missing |
