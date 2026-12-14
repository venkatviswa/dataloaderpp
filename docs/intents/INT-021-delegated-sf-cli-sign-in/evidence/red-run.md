# INT-021 red run

Tests written before the code, Dec 14, 2026, at 70f0f99 plus the new tests. No stubs: the new modules did not exist yet.

Run: `uv run pytest tests/unit/test_core_bindings.py tests/unit/test_sf_cli.py tests/unit/test_salesforce_transport.py tests/unit/test_identity_reader.py tests/unit/test_signin_service.py tests/unit/test_registry_bindings.py tests/unit/test_registry_profiles.py tests/unit/test_cli_signin.py tests/security/test_binding_verification.py`. Result: 8 errors during collection, each a missing module (`dataloaderpp.core.bindings` through the shared fakes, or `dataloaderpp.connectors.salesforce.auth`). `test_registry_profiles.py` collects; its schema test fails (no `verified_user_id` column yet).

```
E   ModuleNotFoundError: No module named 'dataloaderpp.core.bindings'
E   ModuleNotFoundError: No module named 'dataloaderpp.connectors.salesforce.auth'
ERROR tests/unit/test_core_bindings.py
ERROR tests/unit/test_sf_cli.py
ERROR tests/unit/test_salesforce_transport.py
ERROR tests/unit/test_identity_reader.py
ERROR tests/unit/test_signin_service.py
ERROR tests/unit/test_registry_bindings.py
ERROR tests/unit/test_cli_signin.py
ERROR tests/security/test_binding_verification.py
8 errors in 1.24s
```
