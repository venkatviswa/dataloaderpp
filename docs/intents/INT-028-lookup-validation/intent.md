# INT-028: Lookup validation

- **Release:** 0.3.0 (connected read)
- **SPEC IDs:** VAL-04 (lookup references against the target, bounded set-based queries, resolve by configured target external keys), VAL-05 (ambiguous target external IDs, no guessing), VAL-06 (relationship warnings), §10 readiness states
- **ADRs touched:** none
- **Size:** two to three days part-time, one commit for the code, one for the docs
- **Status:** in progress
- **Mockup:** none

## Why

A lookup field (Contact.AccountId, a custom parent lookup, OwnerId) only loads if the parent record exists in the target org. A file usually holds either a target record ID or a parent's own key, such as Account.Legacy_Key__c. This intent checks every lookup value against the target with as few read-only queries as possible, blocks rows whose parent is missing or matches more than one record, and keeps the resolved target IDs for the loader. It never guesses a match.

## Scope

- `src/dataloaderpp/core/mapping.py`: a mapping entry may carry `lookup: {"object": "Account", "field": "Legacy_Key__c"}`, meaning its values are that parent's key and must be resolved to a target ID. Without `lookup`, a reference field's values are target record IDs. `mapping.schema.json` regenerated.
- `src/dataloaderpp/core/lookups.py`:
  - `LOOKUP_CHECKS` codes and their readiness (table below); `LookupReport(readiness, rows, rows_ready, rows_blocked, rows_unchecked, fields, queries, counts)` reusing INT-027's `CheckCount`.
  - `RecordFinder` port: `find(object_name, key_field, values) -> list[(key, record_id)]`, one bounded batch per call; `LookupAccessDeniedError` when the org will not let the user read that object or field.
  - Batch limits: at most 200 values and 8,000 characters of values per query.
- `src/dataloaderpp/engines/lookups.py`: `check_lookups(table, mapping, describe, parents, finder, *, diagnostics, resolved)`:
  - Checks every mapped reference field except `RecordTypeId` (INT-027 checks it against describe; INT-030 translates it). Constants are checked as if every row held them. Blanks are never checked.
  - Queries each distinct value once per field (set-based), in batches, read-only.
  - Writes row diagnostics (lineage row, field, code; no values), and a resolved table: lineage plus one column per lookup field with the 18-character target ID, null where not resolved.
- `src/dataloaderpp/connectors/salesforce/lookups.py`: `SoqlRecordFinder` over INT-024's GET-only transport: builds `SELECT Id, <key> FROM <object> WHERE <key> IN (...)` with every value escaped, follows result pages only on the same query path, and maps refusals to typed errors that never quote the query or the response.

Checks (code: readiness):

| Code | When | Readiness |
|---|---|---|
| `lookup_not_a_reference` | An entry has `lookup` but its field is not a reference field | BLOCKED |
| `lookup_object_not_allowed` | `lookup.object` is not one of the field's parent objects | BLOCKED |
| `lookup_key_invalid` | The key field is not on the parent, or is not a text external ID or ID-lookup field | BLOCKED |
| `lookup_bad_id` | A value meant as a record ID is not 15 or 18 letters and digits | BLOCKED |
| `lookup_wrong_object` | A record ID's prefix belongs to none of the field's parent objects | BLOCKED |
| `lookup_not_found` | No target record has that ID or key | BLOCKED |
| `lookup_ambiguous` | More than one target record has that key | BLOCKED |
| `lookup_unchecked` | The parent's describe was not given, or the org refused the query (access) | UNKNOWN |

## Out of scope

- Translating owners, queues, record types and other configuration records from a source org: INT-030 (translation tables, XREF-01 to 05).
- Native relationship syntax in the Bulk CSV header (XREF-07, B1, V1 per DEC-14).
- Self-lookups and parents created in the same run (multi-object order, §12): later loader intents. Until then the parent must already exist in the target.
- `dlpp mapping check` on a table, which will run this with INT-027: INT-032. Applying resolved IDs when sending: the 0.4.0 loader intents.
- Live runs against an org. Tests use a fake finder and a fake transport only.

## Constraints

- Engines import `core` only; the connector imports `core` only; no new library.
- No value in a finding, count, diagnostic file, error or log line. Query text holds values, so it is never logged or put in an error. The resolved table holds target IDs only.
- Read-only: GET to the query endpoint, nothing else.
- Deterministic: the same table, mapping, describes and finder answers give the same report and files; values are queried in sorted order.
- Tests that must not change: all existing tests. `mapping_sha256` values change, since the hash spells out defaults and every entry gains `lookup: null`; nothing stores the hash yet.

## Decisions made before starting

- Blank means null or only spaces and is never checked. Values are trimmed before checking.
- Record IDs compare on their first 15 characters, case-sensitive. A polymorphic field's ID picks its parent by prefix.
- Keys compare ignoring case unless the key field is case-sensitive, as Salesforce matches external IDs. Only text keys (string, email, auto number) and `Id` are supported in this intent, so values go into SOQL as quoted text.
- A key that matches two or more records blocks every row using it (VAL-05).
- If the org refuses a query for one parent, that field's rows are `lookup_unchecked`, not blocked, and the other fields still run. Any other query failure stops the check with a typed error.
- A row is blocked by any blocking finding; unchecked rows are counted apart and are not ready.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/mapping.py
- src/dataloaderpp/schemas/mapping.schema.json
- src/dataloaderpp/core/lookups.py
- src/dataloaderpp/engines/lookups.py
- src/dataloaderpp/connectors/salesforce/lookups.py
- tests/unit/test_core_mapping.py
- tests/unit/test_core_lookups.py
- tests/unit/test_lookup_engine.py
- tests/unit/test_soql_record_finder.py
- tests/security/test_lookups_keep_no_values.py

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| `tests/unit/test_core_mapping.py` | `lookup` parses, is closed, and is refused without object or field | unknown key `lookup` refused |
| `tests/unit/test_core_lookups.py` | every code has a readiness; report readiness is the worst count | `core.lookups` missing |
| `tests/unit/test_lookup_engine.py` | each code triggered on a synthetic Contact table with a fake finder; IDs and keys resolved; batching bounds; one query per distinct value; polymorphic IDs; constants; blanks skipped; refused parent gives unchecked; resolved and diagnostics files; deterministic | engine missing |
| `tests/unit/test_soql_record_finder.py` | SOQL built and escaped; paging on the same path only; bad names refused; HTTP failures mapped without the body | connector missing |
| `tests/security/test_lookups_keep_no_values.py` | planted values never appear in the report, diagnostics, errors or logs | module missing |

## Done when

- [x] Every check code in the table has a test that triggers it, and a resolvable value passes
- [x] Queries are set-based and bounded (distinct values, batch limits) and read-only
- [x] Resolved and diagnostics files written; no value leaves through report, diagnostics, errors or logs (security test)
- [x] Full gate green on local checks (the network-blocked audit excepted); CI run owed while Actions is stopped
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated
