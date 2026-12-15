# INT-022 red run

Tests written before the code, Dec 15, 2026, at 374689d plus the new tests. No stubs.

Run 1, over the new and changed test files: six modules fail to import:

```
E   ImportError: cannot import name 'DEFAULT_PKCE_NAME' from 'dataloaderpp.application.environments.signin'
E   ImportError: cannot import name 'BrowserSettings' from 'dataloaderpp.core.bindings'
E   ModuleNotFoundError: No module named 'dataloaderpp.connectors.salesforce.auth.pkce'
ERROR tests/unit/test_pkce_flow.py
ERROR tests/unit/test_oauth_client.py
ERROR tests/unit/test_pkce_session.py
ERROR tests/unit/test_signin_pkce.py
ERROR tests/unit/test_cli_signin.py
ERROR tests/security/test_pkce_secrets.py
!!!!!!!!!!!!!!!!!!! Interrupted: 6 errors during collection !!!!!!!!!!!!!!!!!!!!
6 errors in 1.27s
```

Run 2, the model and registry files: no consumer key yet.

```
E           sqlite3.OperationalError: no such column: consumer_key
FAILED tests/unit/test_core_connections.py::test_pkce_profile_names_its_consumer_key
FAILED tests/unit/test_registry_profiles.py::test_schema_has_a_profiles_table
FAILED tests/unit/test_registry_profiles.py::test_consumer_key_round_trips_on_a_pkce_profile
FAILED tests/unit/test_registry_profiles.py::test_registry_refuses_a_consumer_key_on_an_sf_cli_row
4 failed, 48 passed in 0.33s
```

While making them pass, one test assertion was dropped: a challenge pair typed from memory as RFC 7636 appendix B didn't match SHA-256, and the RFC couldn't be checked from this workspace. The test still checks the challenge against `hashlib`'s SHA-256 and its length (43, no padding).
