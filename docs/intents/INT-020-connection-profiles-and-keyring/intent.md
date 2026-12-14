# INT-020: Connection profiles and keyring

- **Release:** 0.3.0 (connected read)
- **SPEC IDs:** CON-02 (named profiles under a leaf; production, sandbox and My Domain sign-in hosts; enterprise trust stores without turning off TLS checks), CON-03 (credentials only in an OS-backed keyring; fail securely when there is none; disconnect clears them), CON-07 (one fixed client, environment and profile context per operation), CON-13 and AC-36 (no password or security token accepted anywhere), ENV-07 (several named profiles per leaf; each operation names one; production stays read-only by default)
- **ADRs touched:** none (ADR-017 already puts secrets only in the OS keyring)
- **Size:** one to two days part-time, one commit for the code, one for the docs
- **Status:** done
- **Mockup:** none

## Why

Before DataLoader++ can sign in to a client's org, it needs somewhere to keep how it signs in: which leaf, which sign-in method and host, and, for browser sign-in, a refresh token. This intent adds named connection profiles under each environment leaf, keeps any secret only in the computer's own keychain under that client's name, refuses to run when no keychain is available, and proves that no password or security token can be entered anywhere.

## Scope

- `src/dataloaderpp/core/connections.py`:
  - `ProfileId` (`profile_` and 32 hex digits) and `new_profile_id()`.
  - `SignInMethod`: `sf_cli` (CON-08, INT-021) and `pkce` (CON-01, INT-022).
  - `LoginHost`: `production` (login.salesforce.com), `sandbox` (test.salesforce.com), `my_domain` (a host ending in `.my.salesforce.com`). `login_url` gives the HTTPS URL.
  - `KeyringRef(service, account)`: service `dataloaderpp/<client ID>`, account `<profile ID>/refresh_token`. Built only by `keyring_ref(client_id, profile_id)`, so a reference never holds free text.
  - `ConnectionProfile(id, environment_id, display_name, method, login_host, my_domain, sf_target, secret_ref, status, created_at, archived_at)`, frozen, unknown keys refused. An `sf_cli` profile names the `sf` alias or username and never has a keyring reference (CON-08 keeps that token in memory only); a `pkce` profile names no `sf` target.
  - `ConnectionContext(client_id, family_id, environment_id, profile_id, method, access_policy)`: the fixed context an operation pins (CON-07).
  - `SecretStore` port (`put`, `get`, `delete`) and `ProfileRepository` port.
  - Errors: `SecureStoreUnavailableError` (`secure_store_unavailable`), `ProfileSecretError` (`profile_secret`: a secret for a method that keeps none, or one from another client), `ProfileNotSignedInError` (`profile_not_signed_in`).
- `src/dataloaderpp/application/environments/connections.py`: `ConnectionProfileService` over the registry, profile repository and secret store: create (sign-in host defaults from the leaf's type), rename, list, get, archive, `store_secret`, `read_secret`, `disconnect` and `pin`. Read and stored secrets are registered with the redactor. Log events carry IDs and kinds only.
- `src/dataloaderpp/infrastructure/registry/migrations.py` and `store.py`: schema version 4 adds `connection_profiles` (unique active name per leaf, never deleted, checks that mirror the model) and the four repository methods.
- `src/dataloaderpp/infrastructure/secrets/`: `OsKeyringStore` over `keyring`. It refuses the fail, null, chained-with-nothing and `keyrings.alt` file backends with `SecureStoreUnavailableError`, never falls back to a file, and maps keyring errors to the same error without their text.
- `src/dataloaderpp/infrastructure/tls.py`: `trusted_ssl_context()` from `truststore`, so sign-in and API calls use the operating system's trust store (corporate CA roots included) with certificate and host checks always on. INT-021 and INT-022 use it in their HTTP clients.
- `src/dataloaderpp/bootstrap.py`: `connection_service()`.
- `src/dataloaderpp/cli/exit_codes.py`: the new error codes.
- `.importlinter`: `truststore` joins `keyring` as forbidden in `core`, `engines` and `application`.

## Out of scope

- Signing in: `sf` CLI (INT-021) and browser PKCE (INT-022). This intent stores and reads the refresh token only.
- Verifying the org and binding it to the leaf, rebind on refresh (CON-04, ENV-12): INT-021 to INT-023.
- `dlpp login`, `dlpp env list` and `dlpp env verify`: INT-021 and INT-032. Profiles in the Environment Manager panel: INT-023 (mockup 04).
- Revoking a refresh token at Salesforce on disconnect: INT-022, which owns the token endpoint. Disconnect here deletes the local copy.
- Proxy settings beyond the standard `HTTPS_PROXY` variables: INT-021's HTTP client.

## Constraints

- No password, security token, session ID or access token is ever written to the registry, workspace, logs or a profile. AC-36 is enforced by `tests/security/test_no_password_inputs.py`.
- Fail securely: no keychain means no secret is saved or read, and the message says so. Never a plaintext fallback.
- Per-client namespaces: a secret's keyring service names its client; the service refuses a reference whose client is not the profile's.
- Archive keeps the row (ENV-10) and deletes the keychain entry first.
- Core imports neither `keyring` nor `truststore`; only `infrastructure` does.
- Tests use a fake secret store; the OS store is tested against fake keyring backends, never the machine's keychain. Synthetic names only.
- Tests that must not change: all existing tests. `test_registry_tree_state.py` pinned the schema at version 3; it now checks the tree-state table at the current version.

## Decisions made before starting

- Venkat, December 14: "Add both", so `keyring` moves from the spike group into the app's dependencies and `truststore` is added. On Linux, `keyring` brings `SecretStorage` and `jeepney` (and through them `cryptography`); on Windows `pywin32-ctypes`; on macOS nothing more.
- DEC-05 (Venkat, December 14): ECA PKCE is the main sign-in, `sf` CLI the fallback, JWT for CI only. JWT is not an MVP method, so `SignInMethod` has two values now.
- DEC-14 (Venkat, December 14): B1 to B5 kept as written; none touches profiles.
- Profile names follow the registry's name rules (unique among active profiles of one leaf, case-blind, nothing that looks like a secret).
- The `sf` target is an alias or username: 1 to 255 characters from letters, digits and `._@+-`, nothing the redactor would change.
- A scratch org signs in through the sandbox host by default; production and developer leaves through the production host. Any leaf may choose My Domain instead.

## Open questions

- None.

## Files that change

- pyproject.toml
- uv.lock
- .importlinter
- src/dataloaderpp/core/connections.py
- src/dataloaderpp/application/environments/__init__.py
- src/dataloaderpp/application/environments/connections.py
- src/dataloaderpp/infrastructure/registry/migrations.py
- src/dataloaderpp/infrastructure/registry/store.py
- src/dataloaderpp/infrastructure/secrets/__init__.py
- src/dataloaderpp/infrastructure/secrets/keyring_store.py
- src/dataloaderpp/infrastructure/tls.py
- src/dataloaderpp/bootstrap.py
- src/dataloaderpp/cli/exit_codes.py
- tests/unit/test_core_connections.py
- tests/unit/test_connection_profile_service.py
- tests/unit/test_keyring_store.py
- tests/unit/test_tls.py
- tests/unit/test_registry_profiles.py
- tests/unit/test_registry_tree_state.py
- tests/security/test_no_password_inputs.py

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_core_connections.py | profile rules per method and host; My Domain host check; `sf` target check; keyring reference shape; unknown keys and a `password` key refused | `dataloaderpp.core.connections` missing |
| tests/unit/test_connection_profile_service.py | create with host defaults; names unique per leaf; archived parents refuse; store, read, disconnect and archive with the fake store; another client's reference refused; `sf_cli` refuses a secret; pin gives the fixed context; secrets registered with the redactor; log lines hold no names | service missing |
| tests/unit/test_keyring_store.py | fail, null, empty chainer and `keyrings.alt` backends refused; a secure fake backend stores, reads and deletes; keyring errors mapped without their text | module missing |
| tests/unit/test_tls.py | context checks certificates and host names; comes from truststore | module missing |
| tests/unit/test_registry_profiles.py | schema version 4; profile rows round trip; never deleted; unique active names | version 3, no table |
| tests/security/test_no_password_inputs.py | no model field, published JSON Schema property, preferences key or CLI option is named like a password or security token; a profile with a `password` key is refused | profile model missing |

## Done when

- [x] Profiles can be created, renamed, listed, archived and pinned under a leaf, with names unique per leaf
- [x] A refresh token is stored, read and deleted only through the keychain, under the profile's client, and the service refuses any other client's reference
- [x] With no secure keychain backend, storing or reading a secret is refused with `secure_store_unavailable` and nothing is written anywhere
- [x] No password or security token is accepted by any model, schema, preferences key or CLI option (AC-36 test)
- [x] `trusted_ssl_context()` uses the OS trust store with checks on
- [x] Full gate green on local checks (the network-blocked audit excepted); CI run owed while Actions is stopped
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated
