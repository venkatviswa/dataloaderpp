# INT-013 red run

Dec 14, 2026, cloud workspace, before any INT-013 code. The registry and service tests failed for the missing table and method; the presenter and dock test files could not import their modules.

```text
      1 15 failed, 20 passed in 1.38s
      1 FAILED tests/unit/test_registry_service.py::test_edit_environment_changes_name_type_and_writes_together
      1 FAILED tests/unit/test_registry_service.py::test_edit_environment_refuses_a_bad_name
      1 FAILED tests/unit/test_registry_service.py::test_edit_environment_refuses_a_second_production
      1 FAILED tests/unit/test_registry_service.py::test_edit_environment_refuses_an_archived_one
      1 FAILED tests/unit/test_registry_tree_state.py::test_a_version_2_file_migrates_and_keeps_its_rows
      1 FAILED tests/unit/test_registry_tree_state.py::test_expanded_nodes_start_empty_and_are_replaced_whole
      1 FAILED tests/unit/test_registry_tree_state.py::test_expanded_nodes_survive_reopening
      1 FAILED tests/unit/test_registry_tree_state.py::test_only_client_and_family_ids_are_kept[Acme Synthetic]
      1 FAILED tests/unit/test_registry_tree_state.py::test_only_client_and_family_ids_are_kept[]
      1 FAILED tests/unit/test_registry_tree_state.py::test_only_client_and_family_ids_are_kept[client_123]
      1 FAILED tests/unit/test_registry_tree_state.py::test_only_client_and_family_ids_are_kept[env_00000000000000000000000000000000]
      1 FAILED tests/unit/test_registry_tree_state.py::test_only_client_and_family_ids_are_kept[recent_00000000000000000000000000000000]
      1 FAILED tests/unit/test_registry_tree_state.py::test_schema_is_version_3_with_a_tree_state_table
      1 FAILED tests/unit/test_registry_tree_state.py::test_service_passes_expanded_nodes_through
      1 FAILED tests/unit/test_registry_tree_state.py::test_the_table_itself_refuses_other_ids
      1 !!!!!!!!!!!!!!!!!!! Interrupted: 2 errors during collection !!!!!!!!!!!!!!!!!!!!
      1 2 errors in 0.22s
      1 E   ModuleNotFoundError: No module named 'dataloaderpp.ui.environment_dock'
      1 E   ModuleNotFoundError: No module named 'dataloaderpp.ui.environments'
      1 ImportError while importing test module '/home/user/dlpp-repo/tests/gui/test_environment_dock.py'.
      1 ImportError while importing test module '/home/user/dlpp-repo/tests/unit/test_ui_environments.py'.
```
