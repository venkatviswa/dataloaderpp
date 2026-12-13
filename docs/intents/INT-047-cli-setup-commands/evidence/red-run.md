# INT-047 red run

Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 13, 2026. Also saved in `.task-notes/INT-047-part1-red.md` and `.task-notes/INT-047-part2-red.md`.

## Part 1, before `cli/commands/clients.py` and `environments.py`

```text
ERROR tests/unit/test_cli_environments.py::test_create_makes_the_family_on_first_use
ERROR tests/unit/test_cli_environments.py::test_access_policy_flags - Asserti...
ERROR tests/unit/test_cli_environments.py::test_second_production_refused - A...
ERROR tests/unit/test_cli_environments.py::test_bad_type_is_usage - Assertion...
ERROR tests/unit/test_cli_environments.py::test_list_marks_production_and_connection_state
ERROR tests/unit/test_cli_environments.py::test_show_and_archive - AssertionE...
ERROR tests/unit/test_cli_environments.py::test_archive_family_needs_the_flag
ERROR tests/unit/test_cli_environments.py::test_env_under_unknown_client - As...
FAILED tests/unit/test_cli_clients.py::test_create_text_and_parity - Assertio...
FAILED tests/unit/test_cli_clients.py::test_create_json_shape - AssertionErro...
FAILED tests/unit/test_cli_clients.py::test_duplicate_name_refused - Assertio...
FAILED tests/unit/test_cli_clients.py::test_list_search_and_all - AssertionEr...
FAILED tests/unit/test_cli_clients.py::test_empty_list_text - AssertionError:...
FAILED tests/unit/test_cli_clients.py::test_show_by_name_or_id - AssertionErr...
FAILED tests/unit/test_cli_clients.py::test_unknown_client - AssertionError: ...
FAILED tests/unit/test_cli_clients.py::test_rename - AssertionError: assert <...
FAILED tests/unit/test_cli_clients.py::test_archive_needs_yes_without_a_terminal
FAILED tests/unit/test_cli_clients.py::test_archive_typed_confirmation - Asse...
FAILED tests/unit/test_cli_clients.py::test_archive_does_not_cascade - Assert...
11 failed, 8 errors in 0.66s

warning: The `UV_NATIVE_TLS` environment variable is deprecated and will be removed in a future release. Use `UV_SYSTEM_CERTS` instead.
Error: No such command 'client'.
exit 2
warning: The `UV_NATIVE_TLS` environment variable is deprecated and will be removed in a future release. Use `UV_SYSTEM_CERTS` instead.
Error: No such command 'env'.
exit 2
```

## Part 2, before `cli/commands/workspaces.py` and `assign`

```text
16 failed, 65 passed in 1.15s
E           AttributeError: 'FileWorkspaceStore' object has no attribute 'reassign'
E           AttributeError: 'SqliteRegistry' object has no attribute 'assign_workspace'. Did you mean: 'add_workspace'?
E           AttributeError: 'WorkspaceService' object has no attribute 'assign'
E       AttributeError: 'FileWorkspaceStore' object has no attribute 'reassign'
E       AttributeError: 'SqliteRegistry' object has no attribute 'assign_workspace'. Did you mean: 'add_workspace'?
E       AttributeError: 'WorkspaceService' object has no attribute 'assign'
Error: No such command 'workspace'.
FAILED tests/security/test_preferences_scan.py::test_two_client_session_leaves_preferences_clean
FAILED tests/unit/test_cli_workspaces.py::test_assign_moves_an_unassigned_workspace
FAILED tests/unit/test_cli_workspaces.py::test_create_for_a_client_and_unassigned
FAILED tests/unit/test_cli_workspaces.py::test_list_is_client_scoped - Assert...
FAILED tests/unit/test_cli_workspaces.py::test_path_prints_the_visibility_warning
FAILED tests/unit/test_cli_workspaces.py::test_show_and_archive_by_name - Ass...
FAILED tests/unit/test_registry_store.py::test_assign_keeps_names_unique - At...
FAILED tests/unit/test_registry_store.py::test_assign_refuses_an_assigned_workspace
FAILED tests/unit/test_registry_store.py::test_assign_workspace_moves_scope_and_folder
FAILED tests/unit/test_workspace_service.py::test_assign_keeps_a_custom_folder
FAILED tests/unit/test_workspace_service.py::test_assign_moves_a_default_workspace
FAILED tests/unit/test_workspace_service.py::test_assign_refuses_assigned_archived_and_bad_clients
FAILED tests/unit/test_workspace_service.py::test_assign_rolls_back_on_a_name_clash
FAILED tests/unit/test_workspace_store.py::test_reassign_in_place - Attribute...
FAILED tests/unit/test_workspace_store.py::test_reassign_moves_the_folder_and_state
FAILED tests/unit/test_workspace_store.py::test_reassign_refuses_a_taken_target
tests/unit/test_registry_store.py:439: AttributeError
tests/unit/test_registry_store.py:453: AttributeError
tests/unit/test_registry_store.py:464: AttributeError
tests/unit/test_workspace_service.py:265: AttributeError
tests/unit/test_workspace_service.py:280: AttributeError
tests/unit/test_workspace_service.py:290: AttributeError
tests/unit/test_workspace_service.py:305: AttributeError
tests/unit/test_workspace_store.py:212: AttributeError
tests/unit/test_workspace_store.py:227: AttributeError
tests/unit/test_workspace_store.py:240: AttributeError
{"ok": false, "exit_code": 2, "error": "usage_error", "message": "No such command 'workspace'."}
```
