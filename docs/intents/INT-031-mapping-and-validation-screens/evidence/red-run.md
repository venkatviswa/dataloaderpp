# INT-031 red run

The new and changed tests run against the base commit 6ccb5c3 (the INT-023 Connect follow-up), Dec 15, 2026, in a temporary worktree with the base source first on the path and the main environment's Python. No stubs.

Each new module fails to collect, because the code it tests doesn't exist yet:

```
== tests/unit/test_mapping_service.py
E   ModuleNotFoundError: No module named 'dataloaderpp.core.mapping_versions'
== tests/unit/test_validation_service.py
E   ModuleNotFoundError: No module named 'dataloaderpp.application.validation'
== tests/unit/test_mapping_view.py
E   ImportError: cannot import name 'SchemaNotCachedError' from 'dataloaderpp.core.schema'
== tests/unit/test_validation_view.py
E   ModuleNotFoundError: No module named 'dataloaderpp.ui.mapping_view'
== tests/gui/test_mapping_page.py, test_validation_page.py, test_shell_map_validate.py
E   ModuleNotFoundError: No module named 'dataloaderpp.application.mappings'  (the GUI fakes)
```

The registry test fails, because the store's one SQLite connection refuses a second thread:

```
== tests/unit/test_registry_store.py
1 failed, 37 passed
E   AssertionError: assert not [ProgrammingError('SQLite objects created in a thread can only be used in that same thread. ...')]
```
