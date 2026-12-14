# INT-030 red run

Tests written before the code, Dec 14, 2026, at 4a99b2b plus the new tests. No stubs: the new modules did not exist yet.

Run 1: `uv run pytest tests/unit/test_core_xref.py tests/unit/test_xref_engine.py tests/unit/test_soql_reference_reader.py tests/security/test_xref_keeps_no_values.py tests/unit/test_recipe_schema.py`. Result: 5 errors during collection, each `ModuleNotFoundError: No module named 'dataloaderpp.core.xref'` (or `connectors.salesforce.xref`).

Run 2, the changed existing files: `uv run pytest tests/unit/test_lookup_engine.py tests/unit/test_core_validation.py tests/unit/test_cli_offline.py`. Result: 4 failed, 101 passed.

Changes after the red run, none changing what a test means: `test_recipe_is_the_default_kind_and_mapping_is_the_other` in `test_core_validation.py` now lists the new kind too.

```
ERROR tests/unit/test_core_xref.py
ERROR tests/unit/test_xref_engine.py
ERROR tests/unit/test_soql_reference_reader.py
ERROR tests/security/test_xref_keeps_no_values.py
ERROR tests/unit/test_recipe_schema.py
!!!!!!!!!!!!!!!!!!! Interrupted: 5 errors during collection !!!!!!!!!!!!!!!!!!!!
5 errors in 1.95s

FAILED tests/unit/test_lookup_engine.py::test_translated_fields_can_be_skipped
FAILED tests/unit/test_core_validation.py::test_a_valid_overrides_file_gives_its_count_and_hash
FAILED tests/unit/test_core_validation.py::test_a_bad_overrides_file_lists_problems_without_values
FAILED tests/unit/test_cli_offline.py::test_validate_translation_overrides - ...
4 failed, 101 passed in 16.65s
```
