# INT-007 red runs

Both runs are before the code they test; synthetic names only.

## Part 1, Dec 13, 2026, 14:40 UTC, at 7582b53

```text
uv run pytest tests/unit/test_core_workspace.py tests/unit/test_volume.py tests/unit/test_workspace_store.py tests/unit/test_workspace_service.py tests/security/test_workspace_isolation.py tests/security/test_state_has_no_values.py tests/unit/test_registry_store.py -q
E   ModuleNotFoundError: No module named 'dataloaderpp.core.workspace'
E   ModuleNotFoundError: No module named 'dataloaderpp.application.workspaces'
ERROR tests/unit/test_core_workspace.py
ERROR tests/unit/test_volume.py
ERROR tests/unit/test_workspace_store.py
ERROR tests/unit/test_workspace_service.py
ERROR tests/security/test_workspace_isolation.py
ERROR tests/security/test_state_has_no_values.py
ERROR tests/unit/test_registry_store.py
!!!!!!!!!!!!!!!!!!! Interrupted: 7 errors during collection !!!!!!!!!!!!!!!!!!!!
```

## Part 2, Dec 13, 2026, before a696e56

```text
uv run pytest tests/unit/test_duckdb_store.py tests/unit/test_workspace_store.py -q
E   ImportError: cannot import name 'DATA_FILE' from 'dataloaderpp.infrastructure.workspace'
ERROR tests/unit/test_duckdb_store.py
ERROR tests/unit/test_workspace_store.py
!!!!!!!!!!!!!!!!!!! Interrupted: 2 errors during collection !!!!!!!!!!!!!!!!!!!!
```
