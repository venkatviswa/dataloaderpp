# INT-006 red run

Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 13, 2026. Also saved in `.task-notes/INT-006-part1-red.md` and `.task-notes/INT-006-part2-red.md`.

## Part 1, before `core/registry.py`, `infrastructure/locations.py` and the store

```text
uv run pytest tests/unit/test_locations.py tests/unit/test_core_registry.py tests/unit/test_registry_store.py -q
E   ModuleNotFoundError: No module named 'dataloaderpp.infrastructure.locations'
E   ModuleNotFoundError: No module named 'dataloaderpp.core.registry'
E   ModuleNotFoundError: No module named 'dataloaderpp.core.registry'
ERROR tests/unit/test_locations.py
ERROR tests/unit/test_core_registry.py
ERROR tests/unit/test_registry_store.py
!!!!!!!!!!!!!!!!!!! Interrupted: 3 errors during collection !!!!!!!!!!!!!!!!!!!!
```

## Part 2, before `application/environments`, at d46b784

```text
uv run pytest tests/unit/test_registry_service.py tests/security/test_registry_has_no_values.py tests/unit/test_cli_exit_codes.py -q
E   ModuleNotFoundError: No module named 'dataloaderpp.application.environments'
E   ModuleNotFoundError: No module named 'dataloaderpp.application.environments'
ERROR tests/unit/test_registry_service.py
ERROR tests/security/test_registry_has_no_values.py
!!!!!!!!!!!!!!!!!!! Interrupted: 2 errors during collection !!!!!!!!!!!!!!!!!!!!
```
