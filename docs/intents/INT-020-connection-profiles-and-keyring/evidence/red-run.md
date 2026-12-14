# INT-020 red run

Tests written before the code, Dec 14, 2026, at deba11b plus the new tests and the two new libraries. No stubs: the new modules did not exist yet.

Run: `uv run pytest tests/unit/test_core_connections.py tests/unit/test_connection_profile_service.py tests/unit/test_keyring_store.py tests/unit/test_tls.py tests/unit/test_registry_profiles.py tests/unit/test_registry_tree_state.py tests/security/test_no_password_inputs.py`. Result: 6 errors during collection, each a missing module or name.

`test_registry_tree_state.py` was already changed to stop pinning version 3, so it passes on its own before and after.

```
E   ModuleNotFoundError: No module named 'dataloaderpp.core.connections'
E   ImportError: cannot import name 'ConnectionProfileService' from 'dataloaderpp.application.environments' (/home/user/dlpp-repo/src/dataloaderpp/application/environments/__init__.py)
E   ModuleNotFoundError: No module named 'dataloaderpp.core.connections'
E   ModuleNotFoundError: No module named 'dataloaderpp.infrastructure.tls'
E   ModuleNotFoundError: No module named 'dataloaderpp.core.connections'
E   ModuleNotFoundError: No module named 'dataloaderpp.core.connections'
ERROR tests/unit/test_core_connections.py
ERROR tests/unit/test_connection_profile_service.py
ERROR tests/unit/test_keyring_store.py
ERROR tests/unit/test_tls.py
ERROR tests/unit/test_registry_profiles.py
ERROR tests/security/test_no_password_inputs.py
6 errors in 0.82s
```
