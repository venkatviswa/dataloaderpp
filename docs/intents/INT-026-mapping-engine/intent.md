# INT-026: Mapping engine

- **Release:** 0.3.0 (connected read)
- **SPEC IDs:** VAL-01, VAL-02, VAL-06 (mapped fields), §10 readiness states, CLI-15 (mapping schema)
- **ADRs touched:** none
- **Size:** two days part-time, one commit for the code, one for the docs
- **Status:** in progress
- **Mockup:** none

## Why

Before anything is written to Salesforce, each source column has to land on the right field for the chosen operation. This gives the app and the CLI one engine that suggests a mapping from the file's columns and the org's describe, and one check that says whether a mapping can be used: ready, warnings, blocked or unknown, with every reason listed.

## Scope

- `src/dataloaderpp/core/mapping.py`:
  - `Operation` (`insert`, `update`, `upsert`, `delete`) and `Readiness` (`PASS_LOCAL`, `WARNING`, `BLOCKED`, `UNKNOWN`, §10).
  - The mapping file model, frozen, unknown keys refused: `schema_version` 1, `mapping_id` (slug), `object`, `operation`, `external_id_field` (upsert only, required there), `fields` (each `{target, source}` or `{target, constant}`, with `clear` for explicit clear intent), `excluded_sources` (columns left out on purpose) and optional `fingerprints` (`source`, `target`, SHA-256).
  - `parse_mapping(bytes)` with a 1 MiB cap, repeated keys and non-finite numbers refused (as recipes, INT-016); `mapping_sha256`; `mapping_json_schema()`.
  - Finding and report models: `MappingFinding(code, readiness, target, source)`, `MappingReport(readiness, findings, counts)`; `Suggestion(source, target, reason, score)`.
  - `source_fingerprint(columns)` and `target_fingerprint(describe)`: the target one covers each field's name, type, length, access and requiredness flags, so a metadata change shows up.
- `src/dataloaderpp/engines/mapping.py`:
  - `suggest_mapping(columns, describe, operation, aliases=None)`: one target per column and no target twice, best first, by exact API name, then label, then a user alias, then type-aware similarity (name tokens, with the column's inferred type from profiling required to fit the field type). Only fields the operation can write are offered; delete offers `Id` only.
  - `check_mapping(mapping, describe, columns)`: the findings below and the overall readiness (blocked beats unknown beats warning beats ready).
- `src/dataloaderpp/schemas/mapping.schema.json`, generated from the model like the recipe schema.
- `dlpp validate --kind mapping FILE`: the offline schema check (CLI-15); the check against an org's describe comes with INT-032.

Findings (code: readiness):

| Code | When | Readiness |
|---|---|---|
| `object_mismatch` | The mapping's object is not the describe's | BLOCKED |
| `target_unknown` | A target field is not on the object | BLOCKED |
| `target_duplicate` | Two entries name the same target | BLOCKED |
| `source_missing` | A source column is not in the file | BLOCKED |
| `read_only_field` | A calculated, auto-number or otherwise not writable field is mapped for this operation (suggested for exclusion, never removed silently) | BLOCKED |
| `required_missing` | Insert or upsert leaves out a field that is createable, not nillable and has no default on create | BLOCKED |
| `id_missing` | Update or delete has no `Id` entry | BLOCKED |
| `external_id_invalid` | Upsert's external ID field is missing from the object, or is not an external ID or `Id` | BLOCKED |
| `external_id_unmapped` | Upsert's external ID field has no entry | BLOCKED |
| `delete_extra_field` | Delete maps anything besides `Id` | BLOCKED |
| `constant_not_allowed` | A constant on delete, or on `Id` or the upsert key | BLOCKED |
| `clear_not_allowed` | Clear intent on insert, or on a field that is not nillable | BLOCKED |
| `stale_source`, `stale_target` | A stored fingerprint no longer matches the file or the describe | BLOCKED |
| `access_unknown`, `type_unknown` | Salesforce did not say whether the mapped field can be written, or its type is new | UNKNOWN |
| `unmapped_source` | A column is neither mapped nor excluded | WARNING |
| `polymorphic_lookup` | A mapped lookup can point at more than one object | WARNING |

## Out of scope

- Relationship targets by external ID (`Parent.Legacy_Key__c`) and lookup checks against the org: INT-028.
- Value checks (length, precision, dates, booleans, restricted picklists, record types): INT-027.
- `.sdl` and Excel mapping import: INT-029.
- Storing an approved mapping and its approval record in the workspace: INT-031 (screen) and INT-033 (frozen plans).
- `dlpp map suggest` and `dlpp map check` against a live describe: INT-032.
- Transforms inside a mapping: recipes already do them (INT-015, INT-016).

## Constraints

- Engines import `core` only (import-linter); no new library.
- Constants and column names can be client data: the file stays in the workspace, and logs and errors carry codes, counts and the mapping hash, never a constant (column and field names may appear in a report, as in INT-050's CLI output).
- Deterministic: the same columns, describe and aliases give the same suggestions in the same order.
- Tests that must not change: all existing tests. Assertions that may change, and why: `tests/unit/test_cli_offline.py` and the published-schema test gain the mapping kind.

## Decisions made before starting

- Name matching ignores case, spaces, underscores and a trailing `__c`; the similarity threshold is 0.8 on a 0 to 1 score, and a suggestion below it is not made.
- Type fit: `boolean` fits checkbox; `integer` and `decimal` fit number, currency, percent and (integer only) int and long; `date` fits date and datetime; `datetime` fits datetime; `text` and `empty` fit text-like fields (string, textarea, picklist, multipicklist, email, phone, url, id, reference). A column with no profile fits anything.
- Booleans are never required: Salesforce sends them as not nillable but defaults them to false.
- Clear intent is only for update and upsert, on nillable fields; blanks elsewhere mean "no change" (LDS-03).
- Upsert needs an external ID field that is `externalId` true or is `Id` itself, and an entry for it.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/mapping.py
- src/dataloaderpp/engines/mapping.py
- src/dataloaderpp/schemas/__init__.py
- src/dataloaderpp/schemas/mapping.schema.json
- src/dataloaderpp/core/validation.py
- src/dataloaderpp/cli/commands/validate.py
- tests/unit/test_core_mapping.py
- tests/unit/test_mapping_engine.py
- tests/unit/test_cli_offline.py
- tests/unit/test_recipe_schema.py
- tests/security/test_mapping_keeps_no_values.py
- tests/fixtures/mapping/**

## Departures

- `src/dataloaderpp/cli/exit_codes.py`: `mapping_too_large` maps to exit code 3 (refused), like `recipe_too_large`, so an oversized mapping is refused rather than reported as an unexpected error.
- `tests/unit/test_core_validation.py`: its "recipe is the only kind" test now checks the two kinds, and two cases cover a valid mapping and a recipe checked as a mapping.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| `tests/unit/test_core_mapping.py` | parse valid files; refuse unknown keys, repeated keys, oversized files, both or neither of source and constant, upsert without an external ID field, an external ID field on other operations; hash ignores key order; fingerprints change with a column or a field flag | `core.mapping` missing |
| `tests/unit/test_mapping_engine.py` | suggestions by API name, label, alias and similarity; type fit; no target twice; read-only fields never offered; delete offers `Id` only; each finding code above; readiness order | engine missing |
| `tests/unit/test_cli_offline.py` | `dlpp validate --kind mapping` passes a good file and lists problems in a bad one, text and JSON | kind missing |
| `tests/unit/test_recipe_schema.py` | the published mapping schema equals the generated one | file missing |
| `tests/security/test_mapping_keeps_no_values.py` | planted constants never appear in errors, findings or logs | module missing |

## Done when

- [x] Suggestions follow the stated order, fit types and never reuse a target, on the INT-024 Account and Case fixtures
- [x] Every finding code in the table has a test that triggers it, and readiness follows blocked, unknown, warning, ready
- [x] `mapping.schema.json` published and `dlpp validate --kind mapping` checks a file offline
- [x] Full gate green on local checks (the network-blocked audit excepted); CI run owed while Actions is stopped
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated
