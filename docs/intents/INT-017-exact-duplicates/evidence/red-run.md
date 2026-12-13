# INT-017 red run

Tests written before the code, Dec 13, 2026, at f49f5e6 plus the new tests. The three files that import the new names failed to import; the changed service, recipe and store tests failed on the missing operation and count.

```
E   ImportError: cannot import name 'TransformDuplicateConflictError' from 'dataloaderpp.core.transforms' (/home/user/dlpp-repo/src/dataloaderpp/core/transforms.py)
E   ImportError: cannot import name 'DeduplicateExact' from 'dataloaderpp.core.transforms' (/home/user/dlpp-repo/src/dataloaderpp/core/transforms.py)
E   ImportError: cannot import name 'TransformDuplicateConflictError' from 'dataloaderpp.core.transforms' (/home/user/dlpp-repo/src/dataloaderpp/core/transforms.py)
ERROR tests/unit/test_dedup_engine.py
ERROR tests/unit/test_core_transforms.py
ERROR tests/security/test_dedup_keeps_no_values.py
3 errors in 0.71s
FAILED tests/unit/test_transform_service.py::test_log_holds_ids_and_counts - ...
FAILED tests/unit/test_transform_service.py::test_deduplicate_stores_the_table_the_review_rows_and_the_count
FAILED tests/unit/test_transform_service.py::test_identical_copies_are_recorded_as_deduplicated
FAILED tests/unit/test_recipe_service.py::test_every_operation_type_is_in_the_test_recipe
FAILED tests/unit/test_recipe_service.py::test_save_list_and_load - dataloade...
FAILED tests/unit/test_recipe_service.py::test_every_operation_runs_end_to_end
```

The service run above was cut to its first lines. Re-run at f49f5e6 with the new recipe model and store tests:

```
FAILED tests/unit/test_core_recipes.py::test_the_spec_deduplicate_step_parses_and_round_trips
FAILED tests/unit/test_workspace_store.py::test_migration_5_adds_deduplicated_counts_with_zero_for_old_rows
2 failed, 51 passed in 4.44s
```
