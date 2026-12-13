# INT-029 red run

Tests written before the code, Dec 13, 2026, at e6fce1e plus the new tests. No module of the intent existed yet. Run: `uv run pytest tests/unit/test_core_mapping_import.py tests/unit/test_sdl_import.py tests/unit/test_mapping_sheet.py tests/unit/test_cli_mapping_import.py tests/security/test_mapping_import_keeps_no_values.py`, then the CLI test file alone.

Result: 4 test modules failed to import (`ModuleNotFoundError: dataloaderpp.core.mapping_import`), and of the 15 CLI tests 14 failed and 1 passed. The one that passed, `test_an_unknown_suffix_needs_a_format`, passed for the wrong reason (the `mapping` command did not exist, which is also a usage error) and now passes because an unknown suffix without `--format` is refused.

Changes after the red run, none changing what a test means: the core tests build models through `parse_contract` so that a refusal is a `ContractError`; one expected line number was corrected (the bad line in `test_nothing_importable_gives_no_mapping` is line 2); the missing-headers test plants a distinctive cell value instead of the word "a"; tests were added for a quoted key with no separator, a bad escape in a constant, the export-direction problems and a file that appears during the import.

```
ERROR tests/unit/test_core_mapping_import.py
ERROR tests/unit/test_sdl_import.py
ERROR tests/unit/test_mapping_sheet.py
ERROR tests/security/test_mapping_import_keeps_no_values.py
FAILED tests/unit/test_cli_mapping_import.py::test_an_sdl_file_becomes_a_mapping_file
FAILED tests/unit/test_cli_mapping_import.py::test_json_output
FAILED tests/unit/test_cli_mapping_import.py::test_problems_are_listed_by_code_and_line
FAILED tests/unit/test_cli_mapping_import.py::test_nothing_importable_writes_nothing
FAILED tests/unit/test_cli_mapping_import.py::test_an_existing_file_is_never_overwritten
FAILED tests/unit/test_cli_mapping_import.py::test_export_direction
FAILED tests/unit/test_cli_mapping_import.py::test_upsert_needs_the_external_id_field
FAILED tests/unit/test_cli_mapping_import.py::test_a_workbook_by_its_suffix
FAILED tests/unit/test_cli_mapping_import.py::test_a_workbook_with_a_header_map_and_a_sheet
FAILED tests/unit/test_cli_mapping_import.py::test_missing_headers_refuse
FAILED tests/unit/test_cli_mapping_import.py::test_an_explicit_format_wins_over_the_suffix
FAILED tests/unit/test_cli_mapping_import.py::test_a_bad_header_map_refuses
FAILED tests/unit/test_cli_mapping_import.py::test_a_too_large_sdl_refuses
FAILED tests/unit/test_cli_mapping_import.py::test_the_written_file_is_valid_for_dlpp_validate
14 failed, 1 passed
```
