# INT-010 red run

Tests written before the code, Dec 13, 2026, at b790aa9 plus the new tests and openpyxl installed. The engine and malicious-input files failed to import; the rest failed because the contracts, the state table, the service methods and the CLI handling did not exist.

```
E   ImportError: cannot import name 'SheetInfo' from 'dataloaderpp.core.imports'
E   ImportError: cannot import name 'MAX_XLSX_ENTRIES' from 'dataloaderpp.core.imports'
ERROR tests/unit/test_xlsx_engine.py
ERROR tests/security/test_malicious_inputs.py
FAILED tests/unit/test_core_imports.py::test_xlsx_defaults - ImportError
FAILED tests/unit/test_import_service.py::test_xlsx_import_stores_source_and_table
FAILED tests/unit/test_workspace_store.py::test_migration_7_adds_an_xlsx_imports_table
FAILED tests/unit/test_cli_offline.py::test_import_in_json - KeyError: 'format'
FAILED tests/unit/test_cli_offline.py::test_import_a_workbook_in_json[.xlsx]
FAILED tests/unit/test_cli_offline.py::test_csv_options_with_a_workbook_are_refused[option0]
FAILED tests/unit/test_cli_offline.py::test_sheets_lists_a_workbook
FAILED tests/security/test_import_state_has_no_values.py::test_state_holds_no_planted_text_after_xlsx_imports
31 failed, 70 passed, 2 errors in 14.73s
```

`test_migration_5_adds_deduplicated_counts_with_zero_for_old_rows` failed too: it rewinds a workspace to version 4, so it now also drops the `xlsx_imports` table that migration 7 re-creates (an assertion change the intent allowed).

The terminal scan then gained a check that the workbook import succeeds, so it cannot pass by refusing, and was run again on its own:

```
FAILED tests/security/test_cli_offline_output_has_no_values.py::test_no_planted_value_reaches_the_terminal[--json]
FAILED tests/security/test_cli_offline_output_has_no_values.py::test_no_planted_value_reaches_the_terminal[--text]
2 failed in 0.89s
```

After the code, two engine-test fixtures were corrected (they built the wrong workbook) and three `cell_text` cases were added for branch coverage; see intent.md, Departures.
