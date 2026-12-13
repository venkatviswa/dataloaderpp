# INT-024: Schema service

- **Release:** 0.3.0 (connected read)
- **SPEC IDs:** §9.2, VAL-06, CON-04 (API version), STO-01
- **ADRs touched:** none
- **Size:** two days part-time, one commit for the code, one for the docs
- **Status:** done
- **Mockup:** none

## Why

Mapping, validation, the Load Advisor and the SOQL workbench all need to know each object's fields: type, length, whether it can be set on create or update, required or not, external IDs, lookups and picklists, including the values a record type allows and which values a dependent picklist allows for each controlling value (§9.2). Fetching that once per org and API version, then reading it from a cache, keeps API use low (BUD-02 counts describes).

## Scope

- `src/dataloaderpp/core/schema.py`:
  - `ApiVersion` (`NN.0`, ordered by number), `MIN_API_VERSION = 60.0`, `choose_api_version(available, pinned)`: the highest available version at or below the pin and at or above the minimum.
  - Frozen models: `ObjectSummary` and `GlobalDescribe`; `PicklistEntry`, `FieldInfo`, `RecordTypeInfo`, `ChildRelationship`, `ObjectDescribe`; `PicklistSet` and `RecordTypePicklists` (UI API, per record type); `SchemaKey(environment_id, org_id, api_version)`; `SchemaWarning(code, object_name, field_name)`.
  - Access and requiredness flags are `bool | None`: `None` means Salesforce did not say, and is shown as unknown, never as false (§9.2, VAL-06).
  - `dependent_values(...)`: the dependent picklist values allowed for one controlling value, from describe `validFor` bitmaps (picklist or checkbox controller) or, for a record type, from the UI API's `validFor` indexes.
  - `unknown_metadata(describe)`: `SchemaWarning`s for fields whose create or update access is unknown, fields of a type DataLoader++ does not know, and polymorphic lookups (VAL-06).
  - Ports: `SchemaSource` (global describe, object describe, record-type picklists) and `SchemaCache` (load, save and clear JSON text by key and entry).
  - Typed errors: `UnsupportedApiVersionError`, `SchemaObjectNotFoundError`, `SchemaAccessDeniedError`, `SchemaFetchError`, `SchemaResponseInvalidError`, `SchemaNameInvalidError`, `RecordTypeNotFoundError`; none quotes a response body.
- `src/dataloaderpp/connectors/salesforce/schema/`:
  - `parse.py`: `parse_versions`, `parse_global_describe`, `parse_object_describe`, `parse_picklist_values` from response bytes, with a size limit (32 MiB) and unknown keys ignored.
  - `client.py`: `HttpGet` protocol (the transport the sign-in intents supply), `DescribeClient(http, api_version)` implementing `SchemaSource` over `/services/data/vNN.0/sobjects/`, `.../sobjects/{name}/describe/` and `.../ui-api/object-info/{name}/picklist-values/{recordTypeId}`; object names and record type IDs are checked before they go into a path; HTTP 404, 401 and 403, and other failures map to the typed errors.
- `src/dataloaderpp/application/schema/service.py`: `SchemaService(source, cache, key)`: `objects()`, `describe(name)`, `picklists(name, record_type_id)` read the cache first and fetch on a miss, an unreadable entry or `refresh=True`; `dependent_values(...)`; `unknown_metadata(name)`; `clear_cache()`. It refuses an API version below the minimum. Logs carry counts and the API version, never object, field or picklist names.
- `docs/SUPPORT_MATRIX.md`: minimum API version 60.0.
- The on-disk `SchemaCache` adapter in `infrastructure/schema_cache/` (`FileSchemaCache`) and `locations.schema_cache_dir`: `<data folder>/cache/schema/env_<id>/<org id>-v<NN>/<hash>.json`, owner-only, written by temp file and replace, with no object name in any path.

## Out of scope

- The HTTP transport itself (HTTPX or the `sf` CLI) and sign-in: INT-021 and INT-022, which supply `HttpGet`.
- Page layouts and layout requiredness (business-policy checks, §9.2): later, with validation (INT-027).
- Operation-specific checks (can this object be updated, can this field be set on upsert): INT-027 uses `FieldInfo`'s flags.
- The object explorer screen and SOQL workbench: INT-025.
- `dlpp` commands for schema: INT-032 (CLI read commands).

## Constraints

- No live Salesforce calls; synthetic describe and UI API responses only (fixtures written by hand, shaped like the documented responses).
- `core` stays standard library and Pydantic; `connectors` imports no `application` or `engines`; `application` reaches the connector only through the `SchemaSource` port (import-linter).
- No new library.
- Schema metadata is not a record value, but picklist values and custom object names can name a client: they stay out of logs, error texts and `registry.sqlite` (ENC-06).
- Tests that must not change: all existing tests. Assertions that may change, and why: none.

## Decisions made before starting

- Minimum API version: 60.0 (SUPPORT_MATRIX left it TBC for this intent). External Client App settings need 60.0 (SPEC [S30]); the Duplicate Rule header's 52.0 floor is below it. The pinned version per release stays a release step.
- Unknown is not false: a missing access or requiredness flag is `None`, reported by `unknown_metadata`.
- Default values are kept as JSON text (Salesforce returns strings, numbers or booleans).
- Field types are kept as Salesforce names them; a type outside the known list is kept, not refused, and reported as unknown metadata.
- The cache stores JSON text per entry; the service validates what it reads back and refetches anything unreadable, so a damaged cache never stops work.

## Open questions

- [x] Where does the schema cache live on disk? Asked Venkat on Dec 13: a cache folder in the data folder named by environment ID (suggested), or a table in `registry.sqlite`. Answered Dec 13: the cache folder in the data folder (`<data folder>/cache/schema`, one folder per environment, org and API version, owner-only, safe to delete).

## Files that change

- src/dataloaderpp/core/schema.py
- src/dataloaderpp/connectors/salesforce/schema/**
- src/dataloaderpp/application/schema/**
- src/dataloaderpp/infrastructure/schema_cache/**
- src/dataloaderpp/infrastructure/locations.py
- tests/unit/test_schema_cache.py
- tests/unit/test_core_schema.py
- tests/unit/test_schema_parse.py
- tests/unit/test_describe_client.py
- tests/unit/test_schema_service.py
- tests/fixtures/schema/**
- tests/security/test_schema_errors_have_no_values.py

## Departures

- Scope grew by the on-disk cache adapter and `locations.schema_cache_dir`, once Venkat chose the cache folder in the data folder (Dec 13); its test file `tests/unit/test_schema_cache.py` joined the list.
- After the red run, the two synthetic record type IDs in the fixtures were found to be 17 characters and were lengthened to 18; no test's meaning changed.
- `unknown_metadata` also warns when an object's own create and update access are both unknown (`object_access_unknown`).

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| `tests/unit/test_core_schema.py` | API version parse and order; choose highest at or below pin and at or above 60.0; refuse when none fits; models frozen; dependent values from describe bitmaps (picklist and checkbox controllers, inactive values left out); from UI API indexes; unknown controlling value; unknown metadata warnings | `core.schema` missing |
| `tests/unit/test_schema_parse.py` | versions list; global describe; Account-like and custom object describe (types, lengths, flags, references, polymorphic owner, record types, child relationships, picklists with `validFor`); missing flags become `None`; default values as JSON text; UI API picklist values; oversized, non-JSON and wrong-shape responses refused without quoting them | parser missing |
| `tests/unit/test_describe_client.py` | paths per call and API version; names and record type IDs checked before use; 404, 401, 403 and 500 mapped; body never in the error | client missing |
| `tests/unit/test_schema_service.py` | cache miss fetches and saves; hit does not fetch; refresh fetches; damaged entry refetched; entries keyed by environment, org and version; version below minimum refused; dependent values for a record type; clear; logs hold no object or field names | service missing |
| `tests/security/test_schema_errors_have_no_values.py` | every schema error and log line leaves out planted object, field, picklist and body text | errors missing |

## Done when

- [x] Describe and UI API responses parse into frozen models with unknown kept as unknown
- [x] Dependent picklist values resolve for picklist and checkbox controllers and per record type
- [x] The service reads from the cache, fetches on a miss or refresh, and keys entries by environment, org and API version
- [x] The on-disk cache adapter lives where Venkat chose, owner-only, with no client name in any path
- [x] SUPPORT_MATRIX records the minimum API version
- [x] Full gate green on local checks (the network-blocked audit excepted); CI run owed while Actions is stopped
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated
