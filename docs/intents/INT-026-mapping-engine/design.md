# INT-026 design

## Problem

A load needs a file that says which column or constant fills each Salesforce field, and a check that says whether that file can work against the org's describe before anything is sent. Suggestions should save typing without ever offering a field the operation cannot write.

## Options considered

| Option | For | Against |
|---|---|---|
| Score every column against every field with one blended number | One ordering rule | Hard to explain why a pick was made; a fuzzy match could beat an exact label |
| Tiered reasons (API name, label, alias, similarity), best pairs taken first | Each suggestion carries a plain reason; exact matches always win; deterministic | Similarity only fills what the exact tiers leave |
| Let the check fix the mapping (drop bad entries) | Fewer findings | Changes the user's file behind their back |

## Chosen approach

Tiered reasons with greedy assignment: every column-field pair that fits gets its best reason; pairs are sorted by reason, score, column order and field order, and taken while neither side is used. Only fields describe says the operation can write are offered (`Id` for update, upsert and delete; delete offers `Id` alone). A typed column (from INT-011 profiling) must fit the field's type in every tier; an untyped column fits anything.

The check never changes the file. It walks the entries (duplicates, missing columns, unknown fields, access, constants on keys, clear intent, unknown types, polymorphic lookups), then the object rules (required fields for insert and upsert, `Id` for update and delete, the upsert key), then the file's columns (mapped, excluded, unmapped) and the stored fingerprints. Readiness is the worst finding: blocked, unknown, warning, then ready. Findings are sorted worst first, then by code and name.

## Interfaces

- `core.mapping`: `Mapping`, `FieldEntry`, `Fingerprints`, `Operation`, `Readiness`, `SourceColumn`, `Suggestion`, `MappingFinding`, `MappingReport`; `parse_mapping(text) -> Mapping`, `mapping_sha256`, `source_fingerprint(columns)`, `target_fingerprint(describe)`, `mapping_json_schema()`, `worst(states)`.
- `engines.mapping`: `suggest_mapping(columns, describe, operation, aliases=None) -> list[Suggestion]`, `check_mapping(mapping, describe, columns) -> MappingReport`, `normalize(name)`.
- `dlpp validate FILE --kind mapping`: valid prints the mapping ID, entry count and hash; problems exit 1 with locations and error types; an oversized file exits 3 with `mapping_too_large`.
- `schemas/mapping.schema.json`, generated from `Mapping`.

## Risks and how the tests cover them

- A fuzzy match beats an exact one, or a target is used twice: `test_no_target_twice_and_best_wins`, `test_exact_api_name_ignores_case_spaces_and_suffix`.
- A read-only or unknown-access field is offered: `test_read_only_and_unknown_access_fields_are_never_offered`, `test_alias_to_a_field_the_operation_cannot_write_is_ignored`.
- Unknown access treated as not allowed: `test_unknown_access_and_type` (UNKNOWN, not BLOCKED).
- A constant (possibly a record value) leaks into an error, finding or log: `tests/security/test_mapping_keeps_no_values.py`.
- A mapping silently goes stale when the file or org changes: `test_stale_fingerprints`.
