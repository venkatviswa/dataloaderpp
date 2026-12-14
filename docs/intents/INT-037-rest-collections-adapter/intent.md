# INT-037: REST Collections adapter

- **Release:** 0.4.0 (MVP loader)
- **SPEC IDs:** §9.3 (REST sObject Collections), LDS-05 (up to 200 records per request), LDS-02 (assignment and duplicate rule headers), §11.2 (job states), §11.3 (outcomes: committed, failed, rolled back, unprocessed, unknown), T-09 (no duplicate writes after a timeout)
- **ADRs touched:** none
- **Size:** two days part-time, one commit for the code, one for the docs
- **Status:** in progress
- **Mockup:** none

## Why

Small loads go through REST sObject Collections: up to 200 records per request, with `allOrNone` stated on every request. This is the first code that can change records in an org, so it has to be exact about three things: it sends only what an approved job holds, it reads Salesforce's answer per record without guessing, and when an answer does not come back it says the outcome is unknown and stops, rather than sending again.

## Scope

- `src/dataloaderpp/core/collections.py` (new):
  - `CollectionsTarget`: object, operation (insert, update or upsert), external ID field for upsert, `all_or_none`, and the request headers from `collections_headers` (LDS-02).
  - `CollectionsRequest`: the input row numbers (lineage) and the JSON body of one request, 1 to 200 records.
  - `RecordStatus` (`committed`, `failed`, `rolled_back`), `RecordError` (status code, fields, message) and `RecordOutcome` (row, status, record ID, created, errors); `BatchOutcome` holds one outcome per row sent.
  - `result_csv(rows)`: the result file layout (row, status, record ID, created, error codes, error fields, error messages).
  - The `CollectionsSink` port and errors with codes: input refused before sending, request refused by Salesforce (nothing committed), access denied, and outcome unknown.
- `src/dataloaderpp/connectors/salesforce/collections.py` (new): `CollectionsClient` implements the port over `/services/data/vNN.0/composite/sobjects`:
  - POST for insert, PATCH for update, PATCH `/{object}/{externalIdField}` for upsert. Delete is refused here (soft delete is V1).
  - Before sending it reads the body back: the record count must equal the rows, `allOrNone` must be present and match the target, every record must be of the target object, and an update record must carry its `Id`.
  - It maps each answer entry to its row by position, as Salesforce documents for Collections; the answer must have exactly one entry per record, and an update's returned ID must equal the ID sent.
  - A record that failed only with `ALL_OR_NONE_OPERATION_ROLLED_BACK` is `rolled_back`, not `failed`.
  - A 401 or 403 is access denied, another 4xx is a refusal with Salesforce's error code only; a 5xx, a network error, a timeout or a 2xx answer it cannot read is outcome unknown, since Salesforce may have saved the records.
- `src/dataloaderpp/application/jobs/collections.py` (new): `CollectionsRun` drives one job through the journal:
  - Before anything is sent it checks that the job is a REST Collections job, the target's operation is the plan's, and the requests cover every expected row exactly once.
  - `begin_submit` is written first, so a job is sent only once. The job stays in Submitting while requests go out, one at a time; a crash there is recovered as Unknown (INT-036).
  - All answered: Running, Collecting, result files (success, failure, unprocessed), then the counts decide Succeeded, Partial or Failed.
  - A refusal or access denied stops the run: that request's rows are failed with the code, the rest are unprocessed.
  - An unknown outcome stops the run at once: the job moves to Unknown, the rows already answered and the rows never sent are kept as result files, and the counts do not add up, so the job stays Unknown for reconciliation (INT-040). Nothing is resent.
  - Logs carry IDs, request numbers, counts and status codes only.
- `src/dataloaderpp/cli/exit_codes.py`: the new error codes.

## Out of scope

- Bulk 2.0 ingest (INT-038) and the choice between the two (done in INT-035).
- Reconciling an Unknown job, the error workbench and retry plans (INT-040).
- `dlpp run` (INT-045) and the HTTP transport behind the sign-in (INT-021); here the transport is a port with a fake in the tests.
- Delete and hard delete; Composite and Composite Graph (V1).
- Retrying a request after a lost answer, or after `UNABLE_TO_LOCK_ROW`: never automatic.

## Constraints

- Core imports stdlib, Pydantic and core only; connectors never import application or engines; application imports core and engines only.
- No record value, field value or Salesforce message in logs or error texts. Messages are kept only in the result files, which are restricted artifacts under the interim storage rule.
- No live Salesforce call; contract tests use synthetic answers shaped as Salesforce documents them.
- No new library.
- Tests that must not change: all existing tests.

## Decisions made before starting

- Collections answers are matched to rows by position, because Salesforce returns them in request order and an insert has no other key; the count check and the update ID check guard it.
- A synchronous run stays in Submitting until every request is answered, so the journal never claims a handle that Salesforce did not give. The job's handle is a local reference made from the job ID.
- "Unknown" rows are the expected rows that appear in no result file; no new result kind is added to the journal schema.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/collections.py
- src/dataloaderpp/connectors/salesforce/collections.py
- src/dataloaderpp/application/jobs/__init__.py
- src/dataloaderpp/application/jobs/collections.py
- src/dataloaderpp/cli/exit_codes.py
- tests/fixtures/collections/README.md
- tests/fixtures/collections/insert-partial.json
- tests/fixtures/collections/insert-rolled-back.json
- tests/fixtures/collections/update-ok.json
- tests/fixtures/collections/upsert-mixed.json
- tests/fixtures/collections/refused.json
- tests/unit/test_core_collections.py
- tests/unit/test_collections_client.py
- tests/unit/test_collections_run.py
- tests/security/test_collections_no_values.py

## Departures

- None yet.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_core_collections.py | target and request contracts; 200-record limit; result file layout | module missing |
| tests/unit/test_collections_client.py | paths and methods per operation; headers; body checks; partial failure; all-or-none rollback; upsert created flag; refusals; access denied; 5xx, network error and unreadable answers as unknown; count and ID mismatch | module missing |
| tests/unit/test_collections_run.py | coverage checks before sending; one submit only; all answered; refusal stops; unknown stops and keeps results; journal states; logs | module missing |
| tests/security/test_collections_no_values.py | no record value or Salesforce message reaches logs, errors or the journal | module missing |
