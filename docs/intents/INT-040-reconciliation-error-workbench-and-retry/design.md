# INT-040 design

## Problem

After a load the user needs one answer per input row, the errors grouped so they can fix them, and a retry that can never send a row twice (§11.3, AC-12, T-09). Collections result files are the app's own and carry the input row number. Bulk 2.0 result files are Salesforce's: they echo the uploaded columns, add `sf__Id`, `sf__Created` or `sf__Error`, carry no row number and are not promised in upload order.

## Options considered

| Option | For | Against |
|---|---|---|
| Match Bulk results by position | Simple | Salesforce does not promise order; a wrong match could retry a saved row |
| Match by key, ambiguous rows held back | Never assigns a result to the wrong row | Identical insert rows cannot be told apart, so they are held back |
| Store the reconciliation | Fast to show again | A second copy of the truth; the result files already are the record |

## Chosen approach

Match by key and compute on demand. The key is the record ID's first 15 characters for update, the external ID value without case for upsert, and every uploaded value of the row for insert (Salesforce returns nothing else that identifies an inserted row). Header names are compared without case. Input rows that share a key, or have a blank key, are ambiguous; an input row answered twice is ambiguous; both become unknown and are never retried. A result row that answers no input row is counted, never assigned. When a Bulk job never started, its unprocessed file is the app's own (INT-038) and is read by row number.

From `sf__Error` only the code (before the first colon) and the field names (after the last colon, before ` --`) are kept, and the field part only when every name in it is an API name, because the message part can repeat a value. Collections files already split codes and fields; messages are never read.

A retry makes a table, not a plan or a job: a new `DERIVED_RESTRICTED` artifact, parent the plan's table, step `retry/1`, holding the safe rows with their input row numbers and payload marks. `is_table` accepts the `retry/` step, so recipes, profiling, exports and plans take it; a new plan for it needs a new approval, so every plan check runs again.

## Interfaces

- `core/reconcile.py`: `RowOutcome`, `RowError(code, fields)`, `RowResult(row, outcome, record_id, errors, ambiguous)`, `Reconciliation(rows, unmatched)` with `count()` and `ambiguous`; `reconcile_collections(rows, success, failure, unprocessed)`, `reconcile_bulk(target, upload, success, failure, unprocessed)`, `parse_sf_error(text)`, `group_errors(rec) -> tuple[ErrorGroup, ...]`, `retry_rows(rec, codes=None) -> RetrySelection`; `RetryStore` port; five errors.
- `engines/retry.py`: `table_rows(path) -> tuple[int, ...]`, `select_rows(source, target, rows) -> int`.
- `application/jobs/reconcile.py`: `ReconcileService(jobs, plans, workspaces, store)` with `reconcile`, `errors` and `create_retry` (returns `RetryTable(table, selection)`).

## Risks and how the tests cover them

- Wrong match retries a saved row: order-independent matching, duplicate, blank, double-answered and unmatched cases in `test_core_reconcile.py`; unknown and ambiguous rows held in the retry tests.
- A value leaks through an error message: `parse_sf_error` cases with values in the field part, and `tests/security/test_reconcile_no_values.py`.
- An upload rebuilt from another plan: the service refuses an upload whose rows are not the plan table's rows or whose operation is not the plan's.
- Python's CSV field size limit (131,072 characters) is left as is: a longer field reads as an unreadable file and refuses the reconciliation rather than guessing.
