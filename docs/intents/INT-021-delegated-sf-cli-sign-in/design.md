# INT-021 design

## Problem

DataLoader++ needs its first live sign-in. SPEC wants delegated sign-in through an existing Salesforce CLI sign-in (CON-08) with no password or security token anywhere (AC-36), the org ID, user and org type read back from Salesforce and checked before anything uses the session (CON-04), a leaf bound to one org with an append-only history (ENV-12, §5.1.1), a plain message when the connected app is blocked (CON-10), and `dlpp login` / `dlpp verify` (CLI-14). INT-003's live run fixed the `sf` contract: `sf org display --json` (id, instanceUrl, username, apiVersion) and `sf org auth show-access-token --json` (accessToken, one warning).

## Options considered

| Option | For | Against |
|---|---|---|
| Ask `sf` for the token per session, keep it in memory, ask again on 401 | Nothing of the CLI's is copied or stored; the CLI keeps refreshing | One subprocess per refresh |
| Read the CLI's own auth files | No subprocess | Reaches into another tool's secrets; format is private and changes |
| Trust `sf org display` for identity | One call | The org type and user ID are not in it, and it is local state, not the org's word |
| Read identity from the org (Organization + User by username) | The org itself says what it is; the same lookup the CLI uses | Two queries per sign-in |

## Chosen approach

`SfCli` calls the `sf` found on `PATH` with fixed argument lists, `stdin` closed, no shell, a 60 s timeout, `SF_TEMP_SHOW_SECRETS` removed and telemetry, update checks and autoupdate off. The target must pass the `SfTarget` rule (no leading hyphen) before any call. `sf`'s JSON refusals become typed errors by matching its error name and documented words: no sign-in, expired, connected app blocked (CON-10), anything else `sf_cli_failed` with only a safe error name. Its own text is never repeated. Versions below 2.136.8 are refused.

`SfCliTokens` holds the token in memory, registers it with the run's redactor, and fetches it again when Salesforce answers 401. `SalesforceHttp` (standard library `http.client`, OS trust store from INT-020) talks only to `*.salesforce.com`, `*.force.com` and `*.cloudforce.com`, only to `/services/...` paths, follows no redirect, caps answers, honours `HTTPS_PROXY`/`NO_PROXY`, and retries once on 401.

`read_identity` picks the newest API version (60.0 or later), reads `Organization` (Id, IsSandbox, OrganizationType, TrialExpirationDate) and the user by escaped username, and refuses when the org differs from what `sf` reported. `verified_type_of` turns those fields into production, sandbox, developer or scratch.

`check_identity` (core) applies the rules in order: the verified type must equal the leaf's expected type; an existing binding's org must match; the profile's verified user must match; with no binding, no other active leaf may already be bound to that org. `SignInService.login_sf_cli` runs every check that needs no sign-in first (leaf active, profile name free, target valid), signs in, checks, asks for confirmation only when the leaf has no binding, then writes the profile (with `verified_user_id`) and, for a first binding, binding version 1. A failure at any step before the writes changes nothing. `verify` repeats the check for a saved profile and binds only after confirmation.

Registry schema version 5 adds `connection_profiles.verified_user_id` and `environment_bindings`, with UPDATE and DELETE refused by triggers and versions unique per leaf. No column holds a token, username or password.

The CLI confirms a first binding by typing the org ID back at a terminal, or by `--confirm-org` when there is no terminal or with `--json`; without either it refuses with the org ID and type shown, so the user can check and rerun.

## Interfaces

- `core/bindings.py`: `canonical_org_id`, `canonical_user_id`, `OrgId`, `UserId`, `VerifiedType`, `AuthMethod`, `verified_type_of`, `OrgIdentity`, `EnvironmentBinding`, `check_identity`, `Confirm`, `OrgSession`, `SessionOpener`, `BindingRepository`, and the mismatch and confirmation errors.
- `core/signin.py`: typed `sf` and Salesforce errors.
- `connectors/salesforce/transport.py`: `SalesforceHttp(instance_url, tokens, ssl_context, *, connection_factory, environ, max_reply_bytes)` with `get`, `post`, `patch`, `send`; `instance_host`.
- `connectors/salesforce/auth/sf_cli.py`: `SfCli`, `SfCliTokens`, `SfCliSessionOpener`; `auth/identity.py`: `read_identity`, `soql_quote`.
- `application/environments/signin.py`: `SignInService(registry, profiles, bindings, connections, opener, *, now, logger)` with `login_sf_cli`, `verify`, `profile_for`; `SignInOutcome`; `NoConnectionProfileError`.
- `SqliteRegistry`: `add_binding`, `latest_binding`, `list_bindings`, `leaves_bound_to`; schema version 5.
- `bootstrap.default_session_opener(environ, redactor)`, `bootstrap.signin_service(environ, *, redactor)`.
- CLI: `dlpp login ENV --method sf-cli --alias A [--name N] [--confirm-org ID]`, `dlpp verify PROFILE|ENV [--confirm-org ID]`.

## Risks and how the tests cover them

- Token leaks: `tests/security/test_binding_verification.py` runs the real opener over fakes and finds the token only in the bearer header, never in arguments, output, logs or any file; `SfCliTokens` and `SalesforceHttp` hide it in `repr`.
- Option injection into `sf`: `test_target_starting_with_a_dash_never_reaches_sf`.
- Wrong org used: type, binding, user and duplicate rules in `test_core_bindings.py` and `test_signin_service.py`; exit 12 in the CLI and security tests.
- Token sent elsewhere: host allowlist, path check, no redirect in `test_salesforce_transport.py`.
- Bindings rewritten: triggers in `test_registry_bindings.py`.
