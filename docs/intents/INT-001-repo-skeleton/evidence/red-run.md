# INT-001 red run

Run on Dec 13, 2026 in the cloud workspace (Linux, Python 3.14.6), before any INT-001 code existed: `pytest tests -q --tb=line -rfE` with plugin autoload off (pytest-qt in that environment needs libEGL, which this machine lacks; INT-001 adds no Qt tests). 46 failed, 1 skipped (the headless-only CLI-17 check). Every failure is a missing script, package, guard or contract, not a syntax or fixture error. Pasted output follows.

```text
FFFFFFFFFFFFFFFFFFFFFFFFFFFFsFFFFFFFFFFFFFFFFFF                          [100%]
=================================== FAILURES ===================================
E   AssertionError: DLPP_DATA_DIR is not set during tests
    assert None is not None
/home/user/dlpp-repo/tests/security/test_data_dir_isolation.py:27: AssertionError: DLPP_DATA_DIR is not set during tests
E   AssertionError: assert False
     +  where False = is_relative_to(PosixPath('/tmp/pytest-of-root/pytest-0'))
     +    where is_relative_to = PosixPath('/root').is_relative_to
     +      where PosixPath('/root') = _env_path('HOME')
/home/user/dlpp-repo/tests/security/test_data_dir_isolation.py:39: AssertionError: assert False
E   ModuleNotFoundError: No module named 'tests.conftest'

During handling of the above exception, another exception occurred:
E   Failed: tests/conftest.py is missing
/home/user/dlpp-repo/tests/security/test_data_dir_isolation.py:20: Failed: tests/conftest.py is missing
E   ModuleNotFoundError: No module named 'tests.conftest'

During handling of the above exception, another exception occurred:
E   Failed: tests/conftest.py is missing
/home/user/dlpp-repo/tests/security/test_data_dir_isolation.py:20: Failed: tests/conftest.py is missing
E   AssertionError: src/dataloaderpp is missing
    assert False
     +  where False = is_dir()
     +    where is_dir = PosixPath('/home/user/dlpp-repo/src/dataloaderpp').is_dir
/home/user/dlpp-repo/tests/security/test_import_boundaries.py:40: AssertionError: src/dataloaderpp is missing
E   AssertionError: src/dataloaderpp is missing
    assert False
     +  where False = is_dir()
     +    where is_dir = PosixPath('/home/user/dlpp-repo/src/dataloaderpp').is_dir
/home/user/dlpp-repo/tests/security/test_import_boundaries.py:40: AssertionError: src/dataloaderpp is missing
E   AssertionError: src/dataloaderpp is missing
    assert False
     +  where False = is_dir()
     +    where is_dir = PosixPath('/home/user/dlpp-repo/src/dataloaderpp').is_dir
/home/user/dlpp-repo/tests/security/test_import_boundaries.py:40: AssertionError: src/dataloaderpp is missing
E   AssertionError: src/dataloaderpp is missing
    assert False
     +  where False = is_dir()
     +    where is_dir = PosixPath('/home/user/dlpp-repo/src/dataloaderpp').is_dir
/home/user/dlpp-repo/tests/security/test_import_boundaries.py:40: AssertionError: src/dataloaderpp is missing
E   AssertionError: src/dataloaderpp is missing
    assert False
     +  where False = is_dir()
     +    where is_dir = PosixPath('/home/user/dlpp-repo/src/dataloaderpp').is_dir
/home/user/dlpp-repo/tests/security/test_import_boundaries.py:40: AssertionError: src/dataloaderpp is missing
E   AssertionError: src/dataloaderpp is missing
    assert False
     +  where False = is_dir()
     +    where is_dir = PosixPath('/home/user/dlpp-repo/src/dataloaderpp').is_dir
/home/user/dlpp-repo/tests/security/test_import_boundaries.py:40: AssertionError: src/dataloaderpp is missing
E   AssertionError: src/dataloaderpp is missing
    assert False
     +  where False = is_dir()
     +    where is_dir = PosixPath('/home/user/dlpp-repo/src/dataloaderpp').is_dir
/home/user/dlpp-repo/tests/security/test_import_boundaries.py:40: AssertionError: src/dataloaderpp is missing
E   AssertionError: src/dataloaderpp is missing
    assert False
     +  where False = is_dir()
     +    where is_dir = PosixPath('/home/user/dlpp-repo/src/dataloaderpp').is_dir
/home/user/dlpp-repo/tests/security/test_import_boundaries.py:40: AssertionError: src/dataloaderpp is missing
E   AssertionError: src/dataloaderpp is missing
    assert False
     +  where False = is_dir()
     +    where is_dir = PosixPath('/home/user/dlpp-repo/src/dataloaderpp').is_dir
/home/user/dlpp-repo/tests/security/test_import_boundaries.py:40: AssertionError: src/dataloaderpp is missing
E   AssertionError: src/dataloaderpp is missing
    assert False
     +  where False = is_dir()
     +    where is_dir = PosixPath('/home/user/dlpp-repo/src/dataloaderpp').is_dir
/home/user/dlpp-repo/tests/security/test_import_boundaries.py:40: AssertionError: src/dataloaderpp is missing
E   AssertionError: src/dataloaderpp is missing
    assert False
     +  where False = is_dir()
     +    where is_dir = PosixPath('/home/user/dlpp-repo/src/dataloaderpp').is_dir
/home/user/dlpp-repo/tests/security/test_import_boundaries.py:40: AssertionError: src/dataloaderpp is missing
E   AssertionError: scripts/check_models.py is missing
    assert False
     +  where False = is_file()
     +    where is_file = PosixPath('/home/user/dlpp-repo/scripts/check_models.py').is_file
/home/user/dlpp-repo/tests/security/test_model_allowlist.py:16: AssertionError: scripts/check_models.py is missing
E   AssertionError: scripts/check_models.py is missing
    assert False
     +  where False = is_file()
     +    where is_file = PosixPath('/home/user/dlpp-repo/scripts/check_models.py').is_file
/home/user/dlpp-repo/tests/security/test_model_allowlist.py:16: AssertionError: scripts/check_models.py is missing
E   AssertionError: scripts/check_models.py is missing
    assert False
     +  where False = is_file()
     +    where is_file = PosixPath('/home/user/dlpp-repo/scripts/check_models.py').is_file
/home/user/dlpp-repo/tests/security/test_model_allowlist.py:16: AssertionError: scripts/check_models.py is missing
E   AssertionError: scripts/check_models.py is missing
    assert False
     +  where False = is_file()
     +    where is_file = PosixPath('/home/user/dlpp-repo/scripts/check_models.py').is_file
/home/user/dlpp-repo/tests/security/test_model_allowlist.py:16: AssertionError: scripts/check_models.py is missing
E   AssertionError: scripts/check_models.py is missing
    assert False
     +  where False = is_file()
     +    where is_file = PosixPath('/home/user/dlpp-repo/scripts/check_models.py').is_file
/home/user/dlpp-repo/tests/security/test_model_allowlist.py:16: AssertionError: scripts/check_models.py is missing
E   AssertionError: scripts/check_models.py is missing
    assert False
     +  where False = is_file()
     +    where is_file = PosixPath('/home/user/dlpp-repo/scripts/check_models.py').is_file
/home/user/dlpp-repo/tests/security/test_model_allowlist.py:16: AssertionError: scripts/check_models.py is missing
E   AssertionError: scripts/check_models.py is missing
    assert False
     +  where False = is_file()
     +    where is_file = PosixPath('/home/user/dlpp-repo/scripts/check_models.py').is_file
/home/user/dlpp-repo/tests/security/test_model_allowlist.py:16: AssertionError: scripts/check_models.py is missing
E   AssertionError: scripts/check_models.py is missing
    assert False
     +  where False = is_file()
     +    where is_file = PosixPath('/home/user/dlpp-repo/scripts/check_models.py').is_file
/home/user/dlpp-repo/tests/security/test_model_allowlist.py:16: AssertionError: scripts/check_models.py is missing
E   AssertionError: scripts/check_models.py is missing
    assert False
     +  where False = is_file()
     +    where is_file = PosixPath('/home/user/dlpp-repo/scripts/check_models.py').is_file
/home/user/dlpp-repo/tests/security/test_model_allowlist.py:16: AssertionError: scripts/check_models.py is missing
E   ConnectionRefusedError: [Errno 111] Connection refused
/root/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/lib/python3.14/socket.py:859: ConnectionRefusedError: [Errno 111] Connection refused
E   ConnectionRefusedError: [Errno 111] Connection refused
/home/user/dlpp-repo/tests/security/test_no_network.py:17: ConnectionRefusedError: [Errno 111] Connection refused
E   OSError: [Errno 97] Address family not supported by protocol
/root/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/lib/python3.14/socket.py:236: OSError: [Errno 97] Address family not supported by protocol
E   AssertionError: Traceback (most recent call last):
        File "<string>", line 2, in <module>
          import dataloaderpp.cli.main
      ModuleNotFoundError: No module named 'dataloaderpp'
      
    assert 1 == 0
     +  where 1 = CompletedProcess(args=['/home/user/scratch/wheelprobe/.venv/bin/python', '-c', "import sys\nimport dataloaderpp.cli.ma...ing>", line 2, in <module>\n    import dataloaderpp.cli.main\nModuleNotFoundError: No module named \'dataloaderpp\'\n').returncode
/home/user/dlpp-repo/tests/security/test_no_pyside6.py:28: AssertionError: Traceback (most recent call last):
E   ModuleNotFoundError: No module named 'dataloaderpp'

During handling of the above exception, another exception occurred:
E   Failed: dataloaderpp.cli.main is missing
/home/user/dlpp-repo/tests/unit/test_cli_stub.py:13: Failed: dataloaderpp.cli.main is missing
E   ModuleNotFoundError: No module named 'dataloaderpp'

During handling of the above exception, another exception occurred:
E   Failed: dataloaderpp.cli.main is missing
/home/user/dlpp-repo/tests/unit/test_cli_stub.py:13: Failed: dataloaderpp.cli.main is missing
E   AssertionError: scripts/check.sh is missing
    assert False
     +  where False = is_file()
     +    where is_file = PosixPath('/home/user/dlpp-repo/scripts/check.sh').is_file
/home/user/dlpp-repo/tests/unit/test_gate_script.py:48: AssertionError: scripts/check.sh is missing
E   AssertionError: scripts/check.sh is missing
    assert False
     +  where False = is_file()
     +    where is_file = PosixPath('/home/user/dlpp-repo/scripts/check.sh').is_file
/home/user/dlpp-repo/tests/unit/test_gate_script.py:48: AssertionError: scripts/check.sh is missing
E   AssertionError: scripts/check.sh is missing
    assert False
     +  where False = is_file()
     +    where is_file = PosixPath('/home/user/dlpp-repo/scripts/check.sh').is_file
/home/user/dlpp-repo/tests/unit/test_gate_script.py:48: AssertionError: scripts/check.sh is missing
E   AssertionError: scripts/check.sh is missing
    assert False
     +  where False = is_file()
     +    where is_file = PosixPath('/home/user/dlpp-repo/scripts/check.sh').is_file
/home/user/dlpp-repo/tests/unit/test_gate_script.py:48: AssertionError: scripts/check.sh is missing
E   AssertionError: scripts/check.sh is missing
    assert False
     +  where False = is_file()
     +    where is_file = PosixPath('/home/user/dlpp-repo/scripts/check.sh').is_file
/home/user/dlpp-repo/tests/unit/test_gate_script.py:48: AssertionError: scripts/check.sh is missing
E   AssertionError: scripts/check.sh is missing
    assert False
     +  where False = is_file()
     +    where is_file = PosixPath('/home/user/dlpp-repo/scripts/check.sh').is_file
/home/user/dlpp-repo/tests/unit/test_gate_script.py:48: AssertionError: scripts/check.sh is missing
E   AssertionError: scripts/check.sh is missing
    assert False
     +  where False = is_file()
     +    where is_file = PosixPath('/home/user/dlpp-repo/scripts/check.sh').is_file
/home/user/dlpp-repo/tests/unit/test_gate_script.py:48: AssertionError: scripts/check.sh is missing
E   AssertionError: scripts/check.sh is missing
    assert False
     +  where False = is_file()
     +    where is_file = PosixPath('/home/user/dlpp-repo/scripts/check.sh').is_file
/home/user/dlpp-repo/tests/unit/test_gate_script.py:48: AssertionError: scripts/check.sh is missing
E   AssertionError: scripts/check.sh is missing
    assert False
     +  where False = is_file()
     +    where is_file = PosixPath('/home/user/dlpp-repo/scripts/check.sh').is_file
/home/user/dlpp-repo/tests/unit/test_gate_script.py:48: AssertionError: scripts/check.sh is missing
E   AssertionError: scripts/check.sh is missing
    assert False
     +  where False = is_file()
     +    where is_file = PosixPath('/home/user/dlpp-repo/scripts/check.sh').is_file
/home/user/dlpp-repo/tests/unit/test_gate_script.py:48: AssertionError: scripts/check.sh is missing
E   AssertionError: scripts/check.sh is missing
    assert False
     +  where False = is_file()
     +    where is_file = PosixPath('/home/user/dlpp-repo/scripts/check.sh').is_file
/home/user/dlpp-repo/tests/unit/test_gate_script.py:48: AssertionError: scripts/check.sh is missing
E   AssertionError: scripts/check.sh is missing
    assert False
     +  where False = is_file()
     +    where is_file = PosixPath('/home/user/dlpp-repo/scripts/check.sh').is_file
/home/user/dlpp-repo/tests/unit/test_gate_script.py:48: AssertionError: scripts/check.sh is missing
E   AssertionError: scripts/scan_deny_list.py is missing
    assert False
     +  where False = is_file()
     +    where is_file = PosixPath('/home/user/dlpp-repo/scripts/scan_deny_list.py').is_file
/home/user/dlpp-repo/tests/unit/test_scan_deny_list.py:13: AssertionError: scripts/scan_deny_list.py is missing
E   AssertionError: scripts/scan_deny_list.py is missing
    assert False
     +  where False = is_file()
     +    where is_file = PosixPath('/home/user/dlpp-repo/scripts/scan_deny_list.py').is_file
/home/user/dlpp-repo/tests/unit/test_scan_deny_list.py:13: AssertionError: scripts/scan_deny_list.py is missing
E   AssertionError: scripts/scan_deny_list.py is missing
    assert False
     +  where False = is_file()
     +    where is_file = PosixPath('/home/user/dlpp-repo/scripts/scan_deny_list.py').is_file
/home/user/dlpp-repo/tests/unit/test_scan_deny_list.py:13: AssertionError: scripts/scan_deny_list.py is missing
E   AssertionError: scripts/scan_deny_list.py is missing
    assert False
     +  where False = is_file()
     +    where is_file = PosixPath('/home/user/dlpp-repo/scripts/scan_deny_list.py').is_file
/home/user/dlpp-repo/tests/unit/test_scan_deny_list.py:13: AssertionError: scripts/scan_deny_list.py is missing
=========================== short test summary info ============================
FAILED tests/security/test_data_dir_isolation.py::test_data_dir_points_at_a_temp_folder
FAILED tests/security/test_data_dir_isolation.py::test_home_points_at_a_temp_folder
FAILED tests/security/test_data_dir_isolation.py::test_real_default_folder_is_outside_the_temp_folders
FAILED tests/security/test_data_dir_isolation.py::test_session_check_flags_a_created_real_folder
FAILED tests/security/test_import_boundaries.py::test_clean_tree_keeps_the_contracts
FAILED tests/security/test_import_boundaries.py::test_planted_bad_import_breaks_a_contract[core-import PySide6\n]
FAILED tests/security/test_import_boundaries.py::test_planted_bad_import_breaks_a_contract[core-import httpx\n]
FAILED tests/security/test_import_boundaries.py::test_planted_bad_import_breaks_a_contract[core-from dataloaderpp import infrastructure\n]
FAILED tests/security/test_import_boundaries.py::test_planted_bad_import_breaks_a_contract[engines-from dataloaderpp import application\n]
FAILED tests/security/test_import_boundaries.py::test_planted_bad_import_breaks_a_contract[application-from dataloaderpp.connectors import salesforce\n]
FAILED tests/security/test_import_boundaries.py::test_planted_bad_import_breaks_a_contract[connectors/salesforce-from dataloaderpp import engines\n]
FAILED tests/security/test_import_boundaries.py::test_planted_bad_import_breaks_a_contract[infrastructure-import PySide6\n]
FAILED tests/security/test_import_boundaries.py::test_planted_bad_import_breaks_a_contract[cli-import PySide6.QtWidgets\n]
FAILED tests/security/test_import_boundaries.py::test_planted_bad_import_breaks_a_contract[cli-from dataloaderpp import ui\n]
FAILED tests/security/test_import_boundaries.py::test_planted_bad_import_breaks_a_contract[ui-from dataloaderpp import infrastructure\n]
FAILED tests/security/test_model_allowlist.py::test_repo_files_pass_and_ship_no_model
FAILED tests/security/test_model_allowlist.py::test_entry_not_on_the_allowlist_fails
FAILED tests/security/test_model_allowlist.py::test_allowed_entry_passes - As...
FAILED tests/security/test_model_allowlist.py::test_denied_publisher_or_family_fails_even_when_allowlisted[Qwen/Qwen3-0.6B-Alibaba]
FAILED tests/security/test_model_allowlist.py::test_denied_publisher_or_family_fails_even_when_allowlisted[BAAI/bge-small-en-v1.5-BAAI]
FAILED tests/security/test_model_allowlist.py::test_denied_publisher_or_family_fails_even_when_allowlisted[thenlper/gte-small-Example Org]
FAILED tests/security/test_model_allowlist.py::test_denied_publisher_or_family_fails_even_when_allowlisted[someone/qwen-ner-finetune-Someone]
FAILED tests/security/test_model_allowlist.py::test_family_match_is_on_word_parts_not_substrings
FAILED tests/security/test_model_allowlist.py::test_unreadable_allowlist_fails_closed
FAILED tests/security/test_no_network.py::test_create_connection_is_blocked
FAILED tests/security/test_no_network.py::test_raw_inet_socket_connect_is_blocked
FAILED tests/security/test_no_network.py::test_inet6_connect_ex_is_blocked - ...
FAILED tests/security/test_no_pyside6.py::test_cli_entry_point_does_not_load_pyside6
FAILED tests/unit/test_cli_stub.py::test_main_prints_not_built_yet_and_returns_zero
FAILED tests/unit/test_cli_stub.py::test_run_exits_with_main_status - Failed:...
FAILED tests/unit/test_gate_script.py::test_all_gates_pass_and_each_one_runs
FAILED tests/unit/test_gate_script.py::test_any_one_failing_gate_fails_the_script[lock --check]
FAILED tests/unit/test_gate_script.py::test_any_one_failing_gate_fails_the_script[ruff check]
FAILED tests/unit/test_gate_script.py::test_any_one_failing_gate_fails_the_script[ruff format --check]
FAILED tests/unit/test_gate_script.py::test_any_one_failing_gate_fails_the_script[mypy]
FAILED tests/unit/test_gate_script.py::test_any_one_failing_gate_fails_the_script[lint-imports]
FAILED tests/unit/test_gate_script.py::test_any_one_failing_gate_fails_the_script[pytest]
FAILED tests/unit/test_gate_script.py::test_any_one_failing_gate_fails_the_script[coverage report]
FAILED tests/unit/test_gate_script.py::test_any_one_failing_gate_fails_the_script[check_models.py]
FAILED tests/unit/test_gate_script.py::test_any_one_failing_gate_fails_the_script[scan_deny_list.py]
FAILED tests/unit/test_gate_script.py::test_any_one_failing_gate_fails_the_script[scan_secrets.py --tracked]
FAILED tests/unit/test_gate_script.py::test_any_one_failing_gate_fails_the_script[audit]
FAILED tests/unit/test_scan_deny_list.py::test_skips_when_the_variable_is_unset
FAILED tests/unit/test_scan_deny_list.py::test_whole_word_match_reports_place_but_not_the_term
FAILED tests/unit/test_scan_deny_list.py::test_clean_files_pass - AssertionEr...
FAILED tests/unit/test_scan_deny_list.py::test_missing_list_file_fails_closed
46 failed, 1 skipped in 0.19s
```
