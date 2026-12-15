# INT-032 design

## Problem

The read commands need a session that is checked the way `dlpp verify` checks it, the schema cache needs to say how old an entry is and to stay current cheaply, and a cache filled for one org or user must never answer for another. INT-024's tests on the cache format and the service must not change.

## Options considered

| Option | For | Against |
|---|---|---|
| Wrap each cache entry in an envelope with `checked_at` | Time travels with the entry | Changes the entry text and names that `test_schema_service.py` checks |
| Entry file's modified time as `checked_at` (chosen) | No format change; `touch` is one `os.utime` | A copy tool that changes file times can make an entry look newer than it is; `--refresh` fetches in full |
| Clear the cache on every sign-in | Simple | Throws away good metadata on every command |
| Identity stamp per environment folder (chosen) | Clears only when org, user or API version changes | One more small file per environment |

## Chosen approach

- `core.schema` gains two optional protocols: `ConditionalSchemaSource` (`object_describe_since`) and `TimedSchemaCache` (`checked_at`, `touch`, `stamp`, `restamp`). The service checks for them at run time, so INT-024's fakes keep working: a source that can't revalidate gives `cached`, a cache with no times gives no age.
- `SchemaKey.user_id` is optional. When set, the service compares `org:user:version` with the environment's stamp on start and, if it differs, clears every org and version folder of that environment before reading.
- `SignInService.connect` repeats `verify`'s checks but never binds: an unbound leaf is refused before a session opens.
- `bootstrap.connected_reads` yields the schema service, the routing service over `/limits` and the SOQL reference reader over the one verified session, at the binding's API version.

## Interfaces

- `SchemaService(source, cache, key, *, clock=...)`; `.age(name) -> timedelta | None`; `.pull(names, *, refresh=False) -> list[PulledObject]`; `.refresh(names) -> list[ObjectDescribe]`.
- `PullOutcome`: `fetched`, `unchanged`, `cached`. `PulledObject(name, outcome, describe)` with `.fields`.
- `DescribeClient.object_describe_since(name, since) -> ObjectDescribe | None`.
- `FileSchemaCache.checked_at / touch / stamp / restamp`.
- `SignInService.connect(profile_id) -> ConnectedSession(session, identity, binding, outcome)`; `EnvironmentNotBoundError` (`environment_not_bound`, exit 3).
- `bootstrap.connected_reads(environ, environment_id, *, redactor=None) -> ConnectedReads(schema, routing, references, identity, binding)`; `bootstrap.reference_reader(http, api_version)`.
- CLI: `dlpp schema pull`, `dlpp mapping check`, `dlpp xref build`, `dlpp budget estimate`; `xref_out_exists` (exit 3).

## Risks and how the tests cover them

- Reading the wrong org: identity mismatch exits 12 with zero requests (`test_identity_mismatch_blocks_before_any_read`); a new org, user or API version clears the cache (`test_a_new_identity_clears_the_environment`).
- Stale metadata trusted: 304 only keeps a copy that was cached; `--refresh` always fetches (`test_schema_pull_refresh_fetches_in_full`).
- Revalidation cost: one request with an If-Modified-Since header and no body (`test_schema_pull_fetches_then_confirms_unchanged`).
- Overwriting files: `xref build` refuses an existing folder before signing in (`test_xref_build_writes_one_file_per_type`).
- Tokens in output: every CLI read test checks the fake access token never appears.
