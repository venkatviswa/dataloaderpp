# INT-050 red run

Tests written before the code, Dec 13, 2026, at 5c94c09 plus the new tests. The diff, validation, service and parity files failed to import; the CLI tests failed because the commands did not exist.

```
E   ModuleNotFoundError: No module named 'dataloaderpp.core.diffs'
E   ModuleNotFoundError: No module named 'dataloaderpp.core.validation'
E   ModuleNotFoundError: No module named 'dataloaderpp.application.diffs'
E   ImportError: cannot import name 'offline_services' from 'dataloaderpp.bootstrap'
ERROR tests/unit/test_core_diffs.py
ERROR tests/unit/test_core_validation.py
ERROR tests/unit/test_diff_engine.py
ERROR tests/unit/test_diff_service.py
ERROR tests/unit/test_cli_parity.py
5 errors in 1.27s
FAILED tests/unit/test_cli_offline.py::test_import_in_json - AssertionError
FAILED tests/unit/test_cli_offline.py::test_diff_two_tables - AssertionError
FAILED tests/unit/test_cli_offline.py::test_export_csv - AssertionError
FAILED tests/security/test_cli_offline_output_has_no_values.py::test_no_planted_value_reaches_the_terminal[--json]
FAILED tests/security/test_cli_offline_output_has_no_values.py::test_no_planted_value_reaches_the_terminal[--text]
26 failed, 5 passed in 6.80s
```

Five CLI cases passed before the change because a missing command is also a usage error (exit 2): the four scope cases and the missing-file case. They guard the commands now that they exist. Two cases were added after the code, for the singular and plural text and for bad CSV options and an unknown export file name.
