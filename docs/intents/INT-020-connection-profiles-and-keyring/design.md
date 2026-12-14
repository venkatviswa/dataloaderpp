# INT-020 design

## Problem

Sign-in (INT-021, INT-022) needs a place to say how DataLoader++ signs in to a leaf, and, for browser sign-in, somewhere safe to keep a refresh token. SPEC wants several named profiles per leaf (ENV-07), secrets only in an OS-backed keyring with no plaintext fallback (CON-03), a fixed context per operation (CON-07), and no password or security token anywhere (CON-13, AC-36).

## Options considered

| Option | For | Against |
|---|---|---|
| Profile rows in `registry.sqlite`, secret in the keyring, the row keeping a reference built from IDs | One store per kind of state (ADR-017); the row holds no secret; the reference can be checked against the profile's client | Two stores to keep in step |
| Keep the whole profile in the keyring as JSON | One store | The keyring is not queryable; names and hosts would sit next to the secret; listing profiles would read secrets |
| Put the reference in free text the user or a file can set | Flexible | A planted reference could read another client's secret |

## Chosen approach

The first option. `ConnectionProfile` is a frozen registry record under an environment leaf. Its `secret_ref` is a `KeyringRef` made only by `keyring_ref(client_id, profile_id)`: service `dataloaderpp/<client ID>`, account `<profile ID>/refresh_token`. The service rebuilds the reference from the profile's own client before every read or delete and refuses one that differs, so a tampered row cannot reach another client's namespace. The registry columns are `keychain_service` and `keychain_account`, because the never-weakened registry test refuses any column named like a secret.

`store_secret` registers the token with the redactor, writes the keyring, then points the profile at it; if the keyring refuses, the profile is unchanged. `disconnect` deletes the keychain entry and clears the reference; `archive_profile` disconnects first. An `sf_cli` profile can never hold a reference, in the model and in a database check.

`OsKeyringStore` asks `keyring` for this computer's backend each call and refuses the fail and null backends, a chainer with no backends (or any insecure one inside), and anything from `keyrings.alt`. Keyring errors become `SecureStoreUnavailableError` with `from None`, so their text never reaches a log.

`trusted_ssl_context()` is a `truststore.SSLContext` with TLS 1.2 or later and checks on. It sits in `infrastructure` for INT-021 and INT-022's HTTP clients.

## Interfaces

- `core/connections.py`: `ProfileId`, `new_profile_id()`, `SignInMethod`, `LoginHost`, `LOGIN_URLS`, `KeyringRef`, `keyring_ref(client_id, profile_id)`, `ConnectionProfile` (`login_url`), `ConnectionContext` (`read_only`), `SecretStore`, `ProfileRepository`, `SecureStoreUnavailableError`, `ProfileSecretError`, `ProfileNotSignedInError`.
- `application/environments/connections.py`: `ConnectionProfileService(registry, profiles, secrets, *, now, redactor, logger)` with `create_profile`, `get_profile`, `list_profiles`, `rename_profile`, `archive_profile`, `store_secret`, `read_secret`, `disconnect`, `pin`; `DEFAULT_HOSTS`.
- `infrastructure/secrets`: `OsKeyringStore(backend=None)` with `put`, `get`, `delete`, `available`.
- `infrastructure/tls.py`: `trusted_ssl_context() -> ssl.SSLContext`.
- `bootstrap.connection_service(environ, *, redactor)`.
- `SqliteRegistry`: `add_profile`, `update_profile`, `get_profile`, `list_profiles`; schema version 4.

## Risks and how the tests cover them

- A secret written somewhere other than the keyring: the profile model has no field for one and refuses unknown keys; `test_no_password_inputs.py` scans every model, schema, settings key and CLI option; `test_registry_has_no_values.py` checks the columns.
- A plaintext fallback on a machine with no keychain: `test_keyring_store.py` refuses each insecure backend, including this container's own fail backend.
- One client reading another's secret: `test_another_clients_reference_is_refused`.
- A secret in a log line: `test_log_lines_hold_ids_not_names_or_secrets`, and read or stored secrets are registered with the redactor.
