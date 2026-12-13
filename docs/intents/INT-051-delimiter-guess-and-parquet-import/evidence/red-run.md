# INT-051 red run

Tests written before the code, Dec 13, 2026, at 1322951 plus the new tests. The two new engine test files failed to import; every other new case failed because the contracts, the migration, the service methods and the CLI handling did not exist.

```
E   ImportError: cannot import name 'DELIMITER_CANDIDATES' from 'dataloaderpp.core.imports'
E   ImportError: cannot import name 'ParquetInvalidError' from 'dataloaderpp.core.imports'
ERROR tests/unit/test_delimiter_guess.py
ERROR tests/unit/test_parquet_engine.py
```

The other eight files, run on their own:

```
FAILED tests/unit/test_core_imports.py::test_delimiter_guess_contract
FAILED tests/unit/test_core_imports.py::test_parquet_errors_have_codes_and_quote_no_name
FAILED tests/unit/test_import_service.py::test_guess_delimiter_reads_the_users_file
FAILED tests/unit/test_import_service.py::test_parquet_import_stores_source_and_table
FAILED tests/unit/test_workspace_store.py::test_migration_8_adds_a_parquet_imports_table
FAILED tests/unit/test_cli_offline.py::test_import_guesses_the_delimiter[|-pipe]
FAILED tests/unit/test_cli_offline.py::test_typed_delimiter_overrides_the_guess
FAILED tests/unit/test_cli_offline.py::test_import_a_parquet_file
FAILED tests/unit/test_cli_parity.py::test_guessed_delimiter_and_parquet_import_agree
FAILED tests/security/test_import_state_has_no_values.py::test_state_holds_no_planted_text_after_parquet_and_guessed_imports
FAILED tests/security/test_cli_offline_output_has_no_values.py::test_no_planted_value_reaches_the_terminal[--json]
FAILED tests/security/test_malicious_inputs.py::test_parquet_size_bomb_refused_before_reading
32 failed, 110 passed in 16.21s
```

(12 of the 32 shown; the full list is in the build log.) `test_migration_5_adds_deduplicated_counts_with_zero_for_old_rows` failed too, because it rewinds a workspace to version 4 and now also drops the `parquet_imports` table (an assertion change the intent allowed). `test_options_with_a_parquet_file_are_refused[--sheet]` passed before the change, since sheet options were already refused for any file that is not a workbook.

After the code, four tests were corrected and one case added; see intent.md, Departures.
