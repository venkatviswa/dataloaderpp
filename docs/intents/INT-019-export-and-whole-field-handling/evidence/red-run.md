# INT-019 red run

Tests written before the code, Dec 13, 2026, at 0c69dfe plus the new and changed tests. The five new files failed to import; the changed core, recipe and store tests failed on the missing operations and table.

```
E   ModuleNotFoundError: No module named 'dataloaderpp.core.exports'
E   ModuleNotFoundError: No module named 'dataloaderpp.application.exports'
ERROR tests/unit/test_whole_field_engine.py
ERROR tests/unit/test_core_exports.py
ERROR tests/unit/test_export_engine.py
ERROR tests/unit/test_export_service.py
ERROR tests/security/test_export_keeps_no_values.py
5 errors in 1.58s
FAILED tests/unit/test_core_transforms.py::test_every_operation_has_an_example
FAILED tests/unit/test_core_transforms.py::test_operation_parses_by_op_and_round_trips[exclude_from_payload]
FAILED tests/unit/test_core_transforms.py::test_operation_parses_by_op_and_round_trips[null_columns]
FAILED tests/unit/test_core_recipes.py::test_the_spec_payload_exclusion_and_null_steps_parse_and_round_trip
FAILED tests/unit/test_recipe_service.py::test_every_operation_type_is_in_the_test_recipe
FAILED tests/unit/test_recipe_service.py::test_every_operation_runs_end_to_end
FAILED tests/unit/test_recipe_service.py::test_same_recipe_twice_gives_the_same_table_bytes
FAILED tests/unit/test_workspace_store.py::test_migration_6_adds_an_exports_table
13 failed, 99 passed in 5.59s
```

`test_whole_field_operations_refuse_the_lineage_column_and_take_no_strategy` passed before the change, because an unknown operation is refused too; it guards the new operations once they exist.
