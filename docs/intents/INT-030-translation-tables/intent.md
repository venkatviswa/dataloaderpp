# INT-030: Translation tables

- **Release:** 0.3.0 (connected read)
- **SPEC IDs:** XREF-01 (versioned translation table per source binding, target binding and reference type), XREF-02 (bounded, set-based, read-only queries by stable key), XREF-03 (ambiguous and missing block; explicit resolution; no fallback to the running user), XREF-04 (inactive target users flagged and blocked), XREF-05 (table version bound into the plan; rebind or metadata refresh invalidates it), XREF-09 (reports by status and reference type, no source IDs), CLI-15 (overrides file with a published JSON Schema, checked by `dlpp validate`), DEC-12 (decided December 14, 2026)
- **ADRs touched:** none (ADR-013 cross-org translation is followed as written)
- **Size:** two to three days part-time, one commit for the code, one for the docs
- **Status:** done
- **Mockup:** none (the Mapping screen shows these results in INT-031)

## Why

Record IDs differ in every org, so an owner, queue, record type, price book or product copied from the source org points at nothing in the target. This intent builds a translation table from each source ID to the target record with the same stable key (Username, queue DeveloperName, SobjectType plus DeveloperName, and so on), blocks rows it cannot translate, and lets the user resolve them explicitly: map a key to a named target record, exclude the rows, or set one default owner in the plan, as Venkat chose for DEC-12. Nothing ever falls back to the person running the load.

## Scope

- `src/dataloaderpp/core/xref.py`:
  - `ReferenceType`: `user`, `queue`, `record_type`, `pricebook`, `product`. Each has a fixed `ReferenceSpec`: object, key fields, fixed filter and active field (table below).
  - `UserKey` (`username` default, `federation_id`, `email`) and `UsernameRule(source_suffix, target_suffix)` for sandbox usernames: a source username ending in the source suffix loses it, then the target suffix is added.
  - `XrefStatus` (`matched`, `ambiguous`, `missing`, `inactive`, `overridden`), `MatchMethod`, `XrefEntry(source_id, source_key, target_id, match_method, status)`.
  - `TranslationTable(reference_type, source_binding_id, target_binding_id, target_org_id, target_schema, user_key, username_rule, overrides_sha256, entries, built_at)` with a computed `version` (`xref-` and the first 16 hex digits of the SHA-256 of everything but `built_at`); `table_bytes` and `parse_table` for the restricted workspace artifact.
  - `translation_version(tables)`: one version for every table a plan uses, for `ExecutionPlan.translation_version`.
  - `require_current(tables, *, target_binding_id, target_schema)`: raises `TranslationStaleError` when the target was rebound or its metadata refreshed since the table was built.
  - `XrefOverrides` file (`version`, `overrides`: reference type, source key, then either `target_key` or `action: "exclude"`), `parse_overrides`, `overrides_sha256`, `overrides_json_schema`.
  - `DEFAULT_OWNER_SETTING = "xref.default_owner"` and `parse_default_owner`: a plan setting `user:<username>` or `queue:<DeveloperName>`.
  - `XREF_CHECKS` codes and their readiness (table below); `XrefReport(readiness, rows, rows_ready, rows_blocked, rows_unchecked, rows_excluded, rows_defaulted, fields, queries, counts, statuses)`, where `statuses` counts table entries by reference type and status (XREF-09).
  - `ReferenceReader` port: `read(spec, key_field, values) -> list[ReferenceRecord]`, one bounded batch per call, the fixed filter applied; `XrefAccessDeniedError` and the other typed errors.
- `src/dataloaderpp/engines/xref.py`:
  - `translation_fields(mapping, describe)`: the mapped reference fields to translate. A field that references only User, Group or both is an owner field (split by ID prefix: `005` user, `00G` queue); `RecordTypeId` is `record_type`; a reference to `Pricebook2` or `Product2` is `pricebook` or `product`. Entries with a `lookup` key or a constant are left to INT-028.
  - `build_table(reference_type, source_ids, source, target, *, ...)`: reads the source records by ID, works out each target key, reads the target records by key, sets each entry's status, then applies the overrides (each override's target key is read from the target too). Returns the table and the number of queries.
  - `resolve_default_owner(setting, target)`: the target ID of the plan's default owner; it must be an active user or an existing queue.
  - `translate(table, fields, tables, *, default_owner_id, diagnostics, translated)`: writes row diagnostics (lineage, field, code; no values) and a translated table (lineage plus one column per field with the target ID, null where not translated) and returns the report.
- `src/dataloaderpp/engines/lookups.py`: `check_lookups` gains a keyword `skip_fields`, so fields that are translated are not also checked as target IDs.
- `src/dataloaderpp/connectors/salesforce/xref.py`: `SoqlReferenceReader` over INT-024's GET-only transport: `SELECT Id, <key fields>[, IsActive] FROM <object> WHERE <key> IN (...)[ AND <fixed filter>]`, every value escaped, pages followed only on the same query path, refusals mapped to typed errors that never quote the query or the response.
- `src/dataloaderpp/core/validation.py`, `src/dataloaderpp/cli/commands/validate.py`: `dlpp validate --kind xref-overrides`.
- `src/dataloaderpp/schemas/`: `xref-overrides.schema.json` published and kept in step by the existing test.

Reference types:

| Type | Object | Key | Fixed filter | Active field |
|---|---|---|---|---|
| `user` | User | Username (or FederationIdentifier, or Email, per `UserKey`) | none | IsActive |
| `queue` | Group | DeveloperName | `Type = 'Queue'` | none |
| `record_type` | RecordType | SobjectType and DeveloperName, compared as `Account.Partner` | none | none (an inactive record type shows as a load error, not here) |
| `pricebook` | Pricebook2 | Name, or the standard price book by `IsStandard` | none | none |
| `product` | Product2 | ProductCode | none | none |

Checks (code: readiness):

| Code | When | Readiness |
|---|---|---|
| `xref_missing` | No target record has the translated key, or the source record was not found | BLOCKED |
| `xref_ambiguous` | Two or more target records have the key | BLOCKED |
| `xref_inactive` | The only match is an inactive user | BLOCKED |
| `xref_not_in_table` | A source ID in the file is not in the table (the table is older than the file) | BLOCKED |
| `xref_wrong_type` | An owner ID's prefix is neither a user nor a queue | BLOCKED |
| `xref_excluded` | An override excludes the rows | not loaded; counted apart, does not block the rest |
| `xref_default_owner` | A missing, ambiguous or inactive owner took the plan's default owner | WARNING |
| `xref_unchecked` | No table was given for the field, or the org refused a query | UNKNOWN |

## Out of scope

- Storing a table in the workspace, the `dlpp xref` commands and running this inside `dlpp mapping check`: INT-032 (CLI read commands). This intent gives `table_bytes` and `parse_table`; the table is a `RAW_RESTRICTED` artifact because it holds source IDs.
- The Mapping screen's view of the results and its resolution controls: INT-031.
- PricebookEntry (Pricebook key plus Product key plus currency): no MVP object (DEC-08) needs it; backlog row added.
- Other configuration lookups by a configured key, file-only translation tables (XREF-06), native relationship syntax (XREF-07) and picklist translation (XREF-08): V1 0.6.0 per DEC-14 and §18.
- Detecting the "Update Records with Inactive Owners" permission (XREF-04 says TBC how): until it can be checked reliably, an inactive owner blocks; the user maps it to an active user or uses the default owner.
- Live runs against an org. Tests use fake readers and a fake transport with synthetic records only.

## Constraints

- Engines import `core` only; the connector imports `core` only; no new library.
- Read-only: GET to the query endpoint, nothing else.
- No source ID, key or value in a report, count, diagnostic, error or log line. Source IDs are only in the table itself, which is restricted (XREF-09). Query text holds values, so it is never logged or put in an error.
- Never match by position, label or name similarity (XREF-02). Never fall back to the running user (XREF-03).
- Deterministic: the same inputs and reader answers give the same table, version, report and files; values are queried in sorted order.
- Tests that must not change: all existing tests. `check_lookups` gains an optional keyword only.

## Decisions made before starting

- DEC-12 (Venkat, December 14): unresolved owners block by default; the plan may name one default owner, a user or a queue, as the override. The default is a plan setting, so it is in the plan hash and shows in review.
- The default owner covers missing, ambiguous and inactive owners only; it never applies to record types, price books or products. Rows that took it are counted and reported as a warning, never silently.
- Usernames, emails, federation IDs and queue DeveloperNames compare ignoring case, as Salesforce does for usernames; any collision is `ambiguous`. Record types compare `SobjectType.DeveloperName` ignoring case. Price book names and product codes compare exactly after trimming.
- Email is not unique, so two users with the same email are `ambiguous`, never a guess.
- The standard price book translates by `IsStandard = true` on both sides, whatever its name.
- An override names a source key, not a source ID, so the file holds no restricted IDs; its target key is read from the target and must resolve to exactly one record (an active user for owners), or the build stops with a typed error naming the override's position only.
- If the org refuses a query for one reference type, that type's fields are `xref_unchecked` and the others still run. Any other failure stops with a typed error.
- A row is blocked by any blocking finding; excluded rows are not loaded and do not block other rows; unchecked rows are not ready.
- Batches: at most 200 values and 8,000 characters of values per query, as in INT-028.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/xref.py
- src/dataloaderpp/engines/xref.py
- src/dataloaderpp/engines/lookups.py
- src/dataloaderpp/connectors/salesforce/xref.py
- src/dataloaderpp/core/validation.py
- src/dataloaderpp/cli/commands/validate.py
- src/dataloaderpp/cli/exit_codes.py
- src/dataloaderpp/schemas/__init__.py
- src/dataloaderpp/schemas/xref-overrides.schema.json
- tests/unit/test_core_xref.py
- tests/unit/test_xref_engine.py
- tests/unit/test_lookup_engine.py
- tests/unit/test_soql_reference_reader.py
- tests/unit/test_core_validation.py
- tests/unit/test_cli_offline.py
- tests/unit/test_recipe_schema.py
- tests/security/test_xref_keeps_no_values.py

## Departures

- The query count is on `BuildOutcome` and `BuildResult`, not on `XrefReport`: queries happen when the tables are built, and `translate` sends none.
- The `ReferenceReader` port takes one `ReferenceQuery` (object, fields, key field, values, one condition from a closed list) instead of a spec and a key field, so the connector checks every name itself and refuses a query with neither a key nor a condition.
- `translate` takes the mapping and the describe, as `check_lookups` does, and works out the fields itself.
- Owner fields are told from user-only fields (`XrefKind.OWNER` and `XrefKind.USER`), and non-owner IDs are checked by their key prefix too, so an ID of another object is `xref_wrong_type`.
- `cli/exit_codes.py` gains the new error codes, all refused (exit 3), so they do not show as internal errors.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_core_xref.py | version ignores build time and changes with any entry, binding or override hash; table round trip; stale on rebind or metadata change; username rule; overrides parse and reject bad shapes; default owner setting parse | `dataloaderpp.core.xref` missing |
| tests/unit/test_xref_engine.py | matched, missing, ambiguous, inactive per type; owner IDs split by prefix; email collisions ambiguous; override map and exclude; default owner covers owners only; source not found; refused query gives unchecked; queries batched and sorted; translated table and diagnostics; report counts by status and type | `dataloaderpp.engines.xref` missing |
| tests/unit/test_lookup_engine.py | `skip_fields` leaves a translated field unchecked by lookups | unexpected keyword |
| tests/unit/test_soql_reference_reader.py | query shape per type with the fixed filter and IsActive; escaping; paging on the same path only; 401, 403, INVALID_FIELD and other errors mapped; bad answers refused | `connectors.salesforce.xref` missing |
| tests/unit/test_core_validation.py, tests/unit/test_cli_offline.py | an overrides file checks valid or lists problems by location | unknown kind |
| tests/unit/test_recipe_schema.py | the published overrides schema matches the model | file missing |
| tests/security/test_xref_keeps_no_values.py | no source ID, key or username in the report, diagnostics, errors or log lines | modules missing |

## Done when

- [x] Every reference type builds a table from fake source and target readers, with each status covered
- [x] Missing, ambiguous and inactive owners block unless an override or the plan's default owner covers them; nothing falls back to the running user
- [x] The table version is stable, changes with any entry or binding, and a rebind or metadata refresh is refused as stale
- [x] Reports count by status and reference type and hold no source ID, key or value
- [x] `dlpp validate --kind xref-overrides` checks an overrides file; its JSON Schema is published
- [x] Full gate green on local checks (the network-blocked audit excepted); CI run owed while Actions is stopped
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated
