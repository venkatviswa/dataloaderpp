# INT-030 design

## Problem

A record copied between orgs keeps its source owner, queue, record type, price book and product IDs, and none of them exist in the target. They have to be translated by a stable key, with every case that cannot be translated with certainty stopped and shown, and with no source ID or key in anything but the restricted table (XREF-01 to XREF-05, XREF-09).

## Options considered

| Option | For | Against |
|---|---|---|
| Reuse INT-028's `RecordFinder` (one key field, returns key and ID) | No new port | Users need IsActive, record types need two fields, queues and the standard price book need a fixed condition; the finder returns pairs only |
| A new `ReferenceReader` port taking a `ReferenceQuery` (object, fields, key field, values, one condition from a closed list) | One port covers every type; the connector can check every name and refuse unbounded queries | One more port and connector |
| Ask the target for every user, queue and record type once | Fewer round trips for small orgs | Unbounded reads; XREF-02 asks for set-based queries by key |

## Chosen approach

The second option. Each reference type has a fixed spec (object, source fields, key field, target fields, match method, optional condition). `build_table` reads the source records by ID in sorted batches of 200, takes each key, applies the username rule for users keyed by Username, reads the target by key in sorted batches, and gives each entry its status: one match is matched (or inactive for a user whose IsActive is not true), more than one is ambiguous, none is missing. The standard price book is read with `IsStandard = true` on the target instead of by name. Overrides then replace an entry's outcome by its source key; a map override's target key is read from the target and must give exactly one record, an active one for users, or the build stops with the override's position only.

`build_for_table` reads the workspace table, splits owner values by key prefix (`005` users, `00G` queues), sends other reference types by their own prefix, and builds one table per type that has values. A refused query (401, 403, INVALID_TYPE, INVALID_FIELD) leaves that type unchecked; the others still run.

`translate` maps each distinct value once to a check code and a target ID, writes diagnostics (lineage, field, code) and a translated table (lineage plus one column per field), and counts rows: blocked beats unchecked beats excluded. The plan's default owner (DEC-12) applies to the field named `OwnerId` only, for missing, ambiguous and inactive entries; a queue default on an owner field that takes users only is refused before anything is written.

## Interfaces

- `core/xref.py`: `ReferenceType`, `XrefKind`, `UserKey`, `UsernameRule`, `XrefStatus`, `MatchMethod`, `XrefEntry`, `TranslationTable` (computed `version`), `table_bytes`, `parse_table`, `translation_version`, `require_current`, `XrefOverride`, `XrefOverrides`, `parse_overrides`, `overrides_sha256`, `overrides_json_schema`, `DEFAULT_OWNER_SETTING`, `DefaultOwner`, `parse_default_owner`, `default_owner_from_settings`, `Condition`, `ReferenceQuery`, `ReferenceReader`, `XREF_CHECKS`, `XrefReport`, `XrefStatusCount` and the typed errors.
- `engines/xref.py`: `translation_fields(mapping, describe) -> tuple[XrefField, ...]`, `build_table(...) -> BuildResult(table, queries)`, `build_for_table(...) -> BuildOutcome(tables, unchecked, queries)`, `resolve_default_owner(owner, target) -> str`, `translate(table, mapping, describe, tables, *, default_owner_id, diagnostics, translated) -> XrefReport`.
- `engines/lookups.py`: `check_lookups(..., skip_fields=frozenset())`.
- `connectors/salesforce/xref.py`: `SoqlReferenceReader(http, api_version).read(query)`.
- `dlpp validate --kind xref-overrides`; `schemas/xref-overrides.schema.json`.

## Risks and how the tests cover them

- A wrong match loads a record under the wrong owner: email collisions and duplicate product codes are ambiguous (`test_email_is_not_unique_so_a_shared_email_is_ambiguous`, `test_a_product_code_held_twice_is_ambiguous`); record types match on object and name (`test_record_types_match_by_object_and_developer_name`); queues only among queues.
- A silent fallback: no code path uses the running user; the default owner is explicit and counted (`test_the_default_owner_covers_owners_only`).
- A stale table: the version covers bindings, schema, rule, overrides hash and entries; `require_current` refuses a rebind or refresh.
- Leaks: `tests/security/test_xref_keeps_no_values.py` plants values and checks the report, logs, diagnostics, translated file and errors.
- Unbounded or injected queries: the connector checks names, refuses a query with neither key nor condition and more than 200 values, escapes values and follows pages on the same path only.
