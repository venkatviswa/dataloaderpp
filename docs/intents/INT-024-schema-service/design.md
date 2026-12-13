# INT-024 design

## Problem

Mapping, validation and the Load Advisor need each object's fields, record types and dependent picklists, read once per org and API version and then from a local cache, without the cache or any error showing a client's object names or picklist values.

## Options considered (the cache, asked Dec 13)

| Option | For | Against |
|---|---|---|
| Cache folder in the data folder | Safe to delete anytime; one folder per environment, org and version; keeps `registry.sqlite` small | One more place on disk |
| Table in `registry.sqlite` | Same number of stores | The registry grows by megabytes per org, and STO-05 keeps it small and free of client content |

Venkat chose the cache folder in the data folder.

## Chosen approach

- `core.schema`: frozen models; access flags `bool | None`; `choose_api_version` with a 60.0 floor; `decode_valid_for` reads the describe bitmap most significant bit first (index *i* is set when `byte[i // 8] & (0x80 >> i % 8)`), a checkbox controller uses index 0 for false and 1 for true, and inactive dependent values are left out; the UI API path uses the record type's `controllerValues` order and `validFor` indexes.
- `connectors.salesforce.schema`: parsers map Salesforce's camelCase keys to model fields, ignore unknown keys, cap a response at 32 MiB and turn any shape problem into `SchemaResponseInvalidError` without quoting; `DescribeClient` checks names and record type IDs before they reach a path and only ever GETs.
- `application.schema.SchemaService`: entries `global`, `object/<name lower case>`, `picklists/<name lower case>/<record type ID>`; a cache entry is validated on read and refetched when damaged or for another object; picklists only for an active, available record type.
- `infrastructure.schema_cache.FileSchemaCache`: `<data folder>/cache/schema/env_<id>/<org id>-v<NN>/<first 32 hex of SHA-256 of the entry name>.json`; folders 0700 and files 0600 on POSIX; temp file, fsync and replace; links in the cache folders are refused; entries over 32 MiB or not UTF-8 count as missing.

## Interfaces

- `choose_api_version(available: list[str], pinned: str) -> str`
- `dependent_values(describe, field_name, controlling_value: str | bool, picklists=None) -> tuple[str, ...]`
- `unknown_metadata(describe) -> list[SchemaWarning]` (codes `object_access_unknown`, `access_unknown`, `type_unknown`, `polymorphic_lookup`)
- `DescribeClient(http: HttpGet, api_version: str)` implementing `SchemaSource`; `HttpGet.get(path) -> HttpReply(status, body)`
- `SchemaService(source, cache, key)`: `objects`, `describe`, `picklists`, `dependent_values`, `unknown_metadata`, `clear_cache`
- `FileSchemaCache(root)` implementing `SchemaCache`; `locations.schema_cache_dir(environ) -> Path`

## Risks and how the tests cover them

- Bit order of `validFor`: parametrized bitmaps including bytes past the first (`AIA=`, `AAE=`).
- A client name leaking through a path, error or log: `tests/security/test_schema_errors_have_no_values.py`, `test_paths_hold_ids_only`, `test_logs_carry_counts_not_names`.
- A damaged or swapped cache entry: `test_damaged_cache_entry_is_fetched_again`, `test_cache_entry_for_another_object_is_not_trusted`.
- Path tricks: `test_names_are_checked_before_any_request`, `test_odd_entry_names_are_refused`, `test_symlinked_key_folder_is_not_followed`.
