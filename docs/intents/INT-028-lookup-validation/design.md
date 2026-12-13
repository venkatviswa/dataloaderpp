# INT-028 design

## Problem

A lookup value has to name a parent record that exists in the target org, either by its record ID or by a key the parent holds. Checking each row on its own would cost one query per row and could leak values into logs and errors. The check must ask as little as possible, never guess between two matches, and keep the target IDs it finds for the loader.

## Options considered

| Option | For | Against |
|---|---|---|
| One query per row | Simple | Thousands of API calls; no budget control |
| Query every distinct value once, in bounded batches, and join the answers back to rows | Few calls; deterministic; values seen once | Batch limits to respect (URL length, IN-list size) |
| Native relationship syntax at load time (XREF-07) | No lookup query at all | Errors only show up after sending; B1 is V1 per DEC-14 |

## Chosen approach

The second. For each mapped reference field (not `RecordTypeId`, which INT-027 and INT-030 own), the values are trimmed and the distinct non-blank ones sorted. Without `lookup`, a value must look like a record ID; its three-character prefix picks the parent among the field's parent objects (so polymorphic fields work), then IDs are grouped on their first 15 characters and asked for in batches. With `lookup`, the parent and key are checked first (a reference field, an allowed parent, a text external ID or ID-lookup key), then keys are grouped ignoring case unless the key is case-sensitive and asked for the same way. Each group resolves to one target ID, none (not found) or several (ambiguous). A refused query marks only that field's values unchecked.

The finder is a port in `core`; the SOQL implementation lives in `connectors` and builds the query from checked names and escaped values, follows `nextRecordsUrl` only under the same query path, and maps HTTP failures to typed errors without the body.

## Interfaces

- `core.mapping.Lookup(object, field)` and `FieldEntry.lookup`.
- `core.lookups`: `LOOKUP_CHECKS`, `RecordFinder`, `LookupReport`, `lookup_readiness(counts)`, `batches(values)`, `MAX_BATCH_VALUES = 200`, `MAX_BATCH_CHARS = 8000`, errors `LookupAccessDeniedError`, `LookupQueryError`, `LookupResponseInvalidError`, `LookupNameInvalidError`, `LookupTableError`.
- `engines.lookups.check_lookups(table, mapping, describe, parents, finder, *, diagnostics, resolved) -> LookupReport`.
- `connectors.salesforce.lookups.SoqlRecordFinder(http, api_version)` and `soql_literal(value)`.

## Risks and how the tests cover them

- SOQL injection through a value or a name: `test_values_are_escaped_inside_quotes`, `test_bad_names_are_refused_before_any_request`.
- Following a page link off the query path: `test_pages_elsewhere_are_refused`.
- Values leaking: `tests/security/test_lookups_keep_no_values.py` and the failure tests in `test_soql_record_finder.py`.
- Too many calls: `test_queries_are_bounded_batches_in_sorted_order`, `test_long_keys_respect_the_character_limit`, `test_keys_resolve_ignoring_case_once_per_distinct_value`.
