# INT-020 gate run

Code in one commit: bb9aa55. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 14, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 4,144 passed, 2 skipped, 5 deselected (83 new). mypy strict, ruff, import contracts (7 kept, with `truststore` and `keyring` now forbidden in core, engines and application), core branch coverage, the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run. GitHub stopped starting jobs on Dec 13 (spending limit), and Venkat chose to keep building on local checks; INT-020 is listed in docs/delivery/ci-owed.md. The keyring backends differ by platform (macOS Keychain, Windows Credential Manager, Secret Service on Linux), so the Windows and macOS CI jobs matter here; the tests use fake backends and pass on any platform.

New libraries (Venkat: "Add both", Dec 14): keyring 25.7.0 (MIT) moves from the spike group into the app; truststore 0.10.5 (MIT) is new. On Linux keyring brings SecretStorage 3.5.0 (BSD-3-Clause), jeepney 0.9.0 (MIT) and through them cryptography (Apache-2.0 or BSD-3-Clause); jaraco.classes, jaraco.context, jaraco.functools and more-itertools (MIT) on every platform; pywin32-ctypes on Windows.

## Done when

- Profiles created, renamed, listed, archived and pinned, names unique per leaf: `tests/unit/test_connection_profile_service.py` (`test_several_profiles_per_leaf_with_unique_names`, `test_rename_keeps_the_id`, `test_archive_deletes_the_secret_first`, `test_pin_gives_the_fixed_context`), `tests/unit/test_registry_profiles.py`.
- Refresh token only in the keychain, under the profile's client; another client's reference refused: `test_store_read_and_disconnect_a_refresh_token`, `test_another_clients_reference_is_refused`.
- No secure backend refuses with `secure_store_unavailable` and writes nothing: `test_no_keychain_saves_nothing`, `tests/unit/test_keyring_store.py`.
- No password or security token anywhere: `tests/security/test_no_password_inputs.py`.
- OS trust store with checks on: `tests/unit/test_tls.py`.
- Red run: `red-run.md`.

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Security] Keychain columns are named `keychain_service` and `keychain_account` so the never-weakened registry column test still holds; the model field stays `secret_ref`.
- [Security] A My Domain host must end in `.my.salesforce.com`; schemes, paths, ports and look-alike suffixes are refused. Other Salesforce clouds (for example `.my.salesforce.mil`) are not accepted yet; a backlog row covers them.
- [Spec] Disconnect deletes the local keychain entry only. Revoking the token at Salesforce needs the token endpoint and comes with INT-022.
- [Spec] An `sf` target cannot start with a hyphen, so it can never be read as an option when INT-021 passes it to `sf`.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
