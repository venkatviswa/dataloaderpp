# INT-032: CLI read commands and offline advise stub

- **Release:** 0.3.0 (connected read)
- **SPEC IDs:** CLI-04, CON-04, CON-06, ENV-04, AC-25 (read), AC-32 (read)
- **ADRs touched:** none (exit codes from ADR-0020 unchanged)
- **Size:** one or two days part-time; split into a and b if it adds more than two modules
- **Status:** done
- **Mockup:** none (CLI only)

## Why

"Will this file load into my org?" from the command line, read-only: pull an org's schema, check a mapping against it, build translation tables and estimate the API budget, each behind the same sign-in check as `dlpp verify`. It also adds the metadata freshness Venkat agreed on Dec 14, so a cached schema says how old it is and stays cheap to keep current.

## Scope

- Schema cache freshness (the INT-024 addition from BUILD_PLAN, built first here): each cached entry records when it was last fetched or confirmed unchanged (`checked_at`, the entry file's modified time, so the cache's file format and entry names stay as they are); `SchemaService.pull(objects, refresh=False)` asks Salesforce with If-Modified-Since for each cached object and a 304 keeps the copy and moves `checked_at` to now; `SchemaService.refresh(objects)` forces a fresh describe of named objects; `SchemaService.age(object)`; the environment's cache is cleared when its org ID, signed-in user or API version changes (an identity stamp per environment folder).
- `DescribeClient.object_describe_since(name, since)` sends If-Modified-Since through `SalesforceHttp.send` and reads 304 as "unchanged".
- `SignInService.connect(profile_id)`: the `dlpp verify` checks (org, user, type, binding) and then the live session, for reads only; a leaf with no binding is refused (sign in with `dlpp login` first).
- `bootstrap.connected_reads(environ, environment_id)`: one verified session and the schema service, limits reader and SOQL reference reader over it; the session's API version is the binding's.
- New commands, all read-only against Salesforce:
  - `dlpp schema pull ENV... [--object NAME]... [--refresh]`: the object list, or the named objects, with field counts, age and whether each was fetched, confirmed unchanged or taken from the cache.
  - `dlpp mapping check MAPPING ENV... --workspace WS --table NAME`: the mapping against the target object's describe and the table's columns (VAL-01, VAL-02, VAL-06); exit 0 ready, 1 warnings or unknowns, 10 blocked.
  - `dlpp xref build --source ENV_ID --target ENV_ID --mapping MAPPING --workspace WS --table NAME --out DIR`: translation tables for the table's reference columns, written as one JSON file per reference type into a new folder.
  - `dlpp budget estimate ENV... --object NAME --records N [--adapter collections|bulk2]`: the recommended route, estimated calls and the org's headroom from `/limits`; exit 13 when it would not fit.
- Parity tests (AC-32 read): each new command and `dlpp env list`, `dlpp verify` and `dlpp advise` give the same result as the service called directly.
- Exit codes for the schema errors (404 and access as refused, 3).

## Out of scope

- Metadata age and Refresh metadata in the window, background fetch, clearing on rebind: INT-023.
- Fresh describe of the plan's objects at submit: INT-035 (it uses `refresh(objects)` from here).
- Saving translation tables into the workspace for a plan: INT-035 and the plan builder; here they go to a new folder only.
- JWT and browser sign-in for reads: INT-022 and V1.
- `advise` is already built (INT-041); the BUILD_PLAN line about a "not built" stub no longer applies.

## Constraints

- No Salesforce write; GET only, plus the one conditional GET. No live call in tests (fake connections).
- No token in output, arguments, logs or the cache; log lines carry IDs and counts only, never object, field or record values (AC-25, AC-32).
- No new library.
- Tests that must not change: `tests/unit/test_schema_service.py`, `tests/unit/test_schema_cache.py`, `tests/unit/test_describe_client.py`, `tests/unit/test_cli_signin.py`, `tests/unit/test_cli_parity.py` (new cases added only). Assertions that may change: none.

## Decisions made before starting

- Reads verify first: a wrong org, user or type exits 12 before any schema, limits or SOQL request.
- `checked_at` is the entry file's modified time: no change to entry names or contents, so INT-024's tests stand. A cache that keeps no times (an in-memory one) reports no age and revalidates by fetching in full.
- If-Modified-Since is the entry's `checked_at` as an HTTP date; on 304 `checked_at` moves to now.
- The identity stamp is only compared when the key carries a user ID (connected reads); offline readers never clear the cache.
- Environments for `xref build` are named by ID (`env_...`, as `dlpp env list --json` shows); the other commands take an ID or CLIENT FAMILY ALIAS like `dlpp verify`.
- `budget estimate` uses default load settings (the plan's own settings come with INT-035).

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/schema.py
- src/dataloaderpp/infrastructure/schema_cache/store.py
- src/dataloaderpp/connectors/salesforce/schema/client.py
- src/dataloaderpp/application/schema/service.py
- src/dataloaderpp/application/environments/signin.py
- src/dataloaderpp/application/environments/__init__.py
- src/dataloaderpp/core/bindings.py
- src/dataloaderpp/bootstrap.py
- src/dataloaderpp/cli/main.py
- src/dataloaderpp/cli/exit_codes.py
- src/dataloaderpp/cli/commands/schema.py
- src/dataloaderpp/cli/commands/mapping.py
- src/dataloaderpp/cli/commands/xref.py
- src/dataloaderpp/cli/commands/budget.py
- src/dataloaderpp/cli/commands/_shared.py
- tests/unit/test_schema_freshness.py
- tests/unit/test_schema_cache.py
- tests/unit/test_describe_client.py
- tests/unit/test_signin_connect.py
- tests/unit/test_cli_reads.py
- tests/unit/test_cli_parity.py
- tests/unit/test_cli_exit_codes.py
- tests/unit/_reads_fakes.py
- src/dataloaderpp/application/schema/__init__.py
- src/dataloaderpp/connectors/salesforce/schema/__init__.py
- src/dataloaderpp/core/xref.py
- src/dataloaderpp/cli/output.py

## Departures

- Revalidation is `SchemaService.pull(objects)`, which reports fetched, unchanged or cached per object, not a `revalidate=` flag on `describe`: `describe` keeps INT-024's behaviour exactly.
- `schema pull` without `--object` always fetches the object list in full (one request); only object describes are revalidated.
- `mapping check` reports `mapped` as the target fields whose source column is in the table, plus `mapped_columns`, `unmapped_columns` and `excluded_columns` counts from the engine's report.
- `xref build` refuses an existing `--out` with the new `xref_out_exists` (exit 3) before any sign-in; the files are owner-only.
- `emit_findings` takes an exit code and error, so `mapping check` can give exit 10 with its result.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_schema_cache.py | `checked_at` is the save time and `touch` moves it; touching a missing entry does nothing; `restamp` clears every folder of one environment only; the stamp file is owner-only | AttributeError: no `checked_at`, `touch`, `stamp`, `restamp` |
| tests/unit/test_describe_client.py | If-Modified-Since is sent as an HTTP date; 304 gives None; 200 gives the describe | AttributeError: no `object_describe_since` |
| tests/unit/test_schema_freshness.py | age of a cached object; `pull` keeps the copy on 304 and moves `checked_at`; a changed object is fetched; `refresh(objects)` always fetches; a source that can't revalidate uses the cache; a new org, user or API version clears the environment; no user ID never clears | ImportError: no `PullOutcome` |
| tests/unit/test_signin_connect.py | connect returns the verified session; a wrong org, user or type blocks; an unbound leaf is refused before any session opens | ImportError: no `EnvironmentNotBoundError` |
| tests/unit/test_cli_reads.py | `schema pull` with and without objects and `--refresh`; `mapping check` ready, warnings and blocked exit codes; `xref build` writes one file per type into a new folder and refuses an existing one; `budget estimate` within and over budget; identity mismatch exits 12 with no read; no token in any output | No such command (exit 2) |
| tests/unit/test_cli_parity.py | the new commands and `env list`, `verify`, `advise` match the services called directly | ImportError: no `connected_reads` |
| tests/unit/test_cli_exit_codes.py | every schema error and `environment_not_bound` has an exit code | ImportError: no `EnvironmentNotBoundError` |

## Done when

- [x] `schema pull`, `mapping check`, `xref build` and `budget estimate` run against fake connections with the exit codes above (tests)
- [x] A revalidated object costs one request with no body when unchanged (test counts requests)
- [x] Wrong org, user or type: exit 12 and zero read requests (test)
- [x] Parity for every CLI-04 command (tests)
- [x] Full gate green (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit

Closed on local checks. Owed: the GitHub Actions run on Linux, Windows and macOS once Actions works again (docs/delivery/ci-owed.md), and a live run of the four commands against Venkat's Developer Edition org with the end-to-end run (INT-046).
