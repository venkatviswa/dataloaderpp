# INT-027 red run

Tests written before the code, Dec 13, 2026, at 6e57755 plus the new tests. The models in `core/preflight.py` were real (check codes, options, counts, report); `combined_readiness`, `row_state` and `run_preflight` raised `NotImplementedError`, so the failures are about missing behaviour, not imports. Run: `uv run pytest tests/unit/test_core_preflight.py tests/unit/test_preflight_engine.py tests/security/test_preflight_keeps_no_values.py`.

Result: 77 failed, 2 passed, every failure ending in `NotImplementedError`. The two that passed check what the models already gave: `test_every_check_has_a_readiness_and_none_is_unknown` and `test_options_refuse_bad_ids_and_repeated_record_types`.

One test-data change after the red run, not changing what any test means: the test describe gained a `RecordTypeId` reference field, which every real Account describe with record types has and the hand-written fixture left out; without it the two record type tests saw an unknown target and checked nothing. Two lint fixes in the tests (a deliberate naive date-time marked as such, list unpacking) changed no behaviour.

```
FAILED tests/unit/test_core_preflight.py::test_combined_readiness[PASS_LOCAL-counts0-PASS_LOCAL]
FAILED tests/unit/test_core_preflight.py::test_combined_readiness[PASS_LOCAL-counts1-WARNING]
FAILED tests/unit/test_core_preflight.py::test_combined_readiness[UNKNOWN-counts2-UNKNOWN]
FAILED tests/unit/test_core_preflight.py::test_combined_readiness[WARNING-counts3-BLOCKED]
FAILED tests/unit/test_core_preflight.py::test_combined_readiness[BLOCKED-counts4-BLOCKED]
FAILED tests/unit/test_core_preflight.py::test_row_state
FAILED tests/unit/test_preflight_engine.py::test_clean_insert_passes
FAILED tests/unit/test_preflight_engine.py::test_required_blank_on_insert_only
FAILED tests/unit/test_preflight_engine.py::test_blanks_are_never_value_checked
FAILED tests/unit/test_preflight_engine.py::test_clear_intent_blank_is_fine
FAILED tests/unit/test_preflight_engine.py::test_key_blank
FAILED tests/unit/test_preflight_engine.py::test_duplicate_ids_compare_the_first_15_characters
FAILED tests/unit/test_preflight_engine.py::test_duplicate_upsert_keys_ignore_case_unless_case_sensitive
FAILED tests/unit/test_preflight_engine.py::test_duplicate_blank_keys_are_only_blank
FAILED tests/unit/test_preflight_engine.py::test_id_format_and_prefix[xyz-bad_id]
FAILED tests/unit/test_preflight_engine.py::test_id_format_and_prefix[001000000000001A-bad_id]
FAILED tests/unit/test_preflight_engine.py::test_id_format_and_prefix[001-00000000001-bad_id]
FAILED tests/unit/test_preflight_engine.py::test_id_format_and_prefix[003000000000001AAA-id_wrong_object]
FAILED tests/unit/test_preflight_engine.py::test_id_format_and_prefix[001000000000001-None]
FAILED tests/unit/test_preflight_engine.py::test_id_format_and_prefix[ 001000000000001AAA -None]
FAILED tests/unit/test_preflight_engine.py::test_too_long_is_never_cut
FAILED tests/unit/test_preflight_engine.py::test_numbers[AnnualRevenue-12.5-too_many_decimals]
FAILED tests/unit/test_preflight_engine.py::test_numbers[AnnualRevenue-abc-not_a_number]
FAILED tests/unit/test_preflight_engine.py::test_numbers[AnnualRevenue-1,000-not_a_number]
FAILED tests/unit/test_preflight_engine.py::test_numbers[AnnualRevenue-1e5-not_a_number]
FAILED tests/unit/test_preflight_engine.py::test_numbers[AnnualRevenue-.5-not_a_number]
FAILED tests/unit/test_preflight_engine.py::test_numbers[AnnualRevenue- 42 -None]
FAILED tests/unit/test_preflight_engine.py::test_numbers[AnnualRevenue-111111111111111111-None]
FAILED tests/unit/test_preflight_engine.py::test_numbers[AnnualRevenue-1111111111111111111-number_too_large]
FAILED tests/unit/test_preflight_engine.py::test_numbers[Rating_Score__c-999.99-None]
FAILED tests/unit/test_preflight_engine.py::test_numbers[Rating_Score__c-0001.5-None]
FAILED tests/unit/test_preflight_engine.py::test_numbers[Rating_Score__c-1234.5-number_too_large]
FAILED tests/unit/test_preflight_engine.py::test_numbers[Rating_Score__c-1.234-too_many_decimals]
FAILED tests/unit/test_preflight_engine.py::test_numbers[Seats__c-3.0-not_a_whole_number]
FAILED tests/unit/test_preflight_engine.py::test_numbers[Seats__c--3-None]
FAILED tests/unit/test_preflight_engine.py::test_numbers[Seats__c-1234567890-number_too_large]
FAILED tests/unit/test_preflight_engine.py::test_too_many_decimals_is_a_warning_row
FAILED tests/unit/test_preflight_engine.py::test_dates_and_datetimes[Close_Date__c-2026-02-30-bad_date]
FAILED tests/unit/test_preflight_engine.py::test_dates_and_datetimes[Close_Date__c-28/02/2026-bad_date]
FAILED tests/unit/test_preflight_engine.py::test_dates_and_datetimes[Close_Date__c-2026-2-8-bad_date]
FAILED tests/unit/test_preflight_engine.py::test_dates_and_datetimes[Close_Date__c- 2026-02-28 -None]
FAILED tests/unit/test_preflight_engine.py::test_dates_and_datetimes[Seen_At__c-2026-02-28T10:00:00-datetime_without_zone]
FAILED tests/unit/test_preflight_engine.py::test_dates_and_datetimes[Seen_At__c-2026-02-28T10:00:00.5-datetime_without_zone]
FAILED tests/unit/test_preflight_engine.py::test_dates_and_datetimes[Seen_At__c-2026-02-28 10:00:00Z-bad_datetime]
FAILED tests/unit/test_preflight_engine.py::test_dates_and_datetimes[Seen_At__c-2026-13-01T00:00:00Z-bad_datetime]
FAILED tests/unit/test_preflight_engine.py::test_dates_and_datetimes[Seen_At__c-2026-02-28T25:00:00Z-bad_datetime]
FAILED tests/unit/test_preflight_engine.py::test_dates_and_datetimes[Seen_At__c-yesterday-bad_datetime]
FAILED tests/unit/test_preflight_engine.py::test_dates_and_datetimes[Seen_At__c-2026-02-28T10:00:00-0800-None]
FAILED tests/unit/test_preflight_engine.py::test_dates_and_datetimes[Seen_At__c-2026-02-28T10:00Z-None]
FAILED tests/unit/test_preflight_engine.py::test_booleans[TRUE-True]
FAILED tests/unit/test_preflight_engine.py::test_booleans[no-True]
FAILED tests/unit/test_preflight_engine.py::test_booleans[1-True]
FAILED tests/unit/test_preflight_engine.py::test_booleans[ yes -True]
FAILED tests/unit/test_preflight_engine.py::test_booleans[False-True]
FAILED tests/unit/test_preflight_engine.py::test_booleans[0-True]
FAILED tests/unit/test_preflight_engine.py::test_booleans[maybe-False]
FAILED tests/unit/test_preflight_engine.py::test_booleans[2-False]
FAILED tests/unit/test_preflight_engine.py::test_booleans[y-False]
FAILED tests/unit/test_preflight_engine.py::test_unrestricted_picklist_values_warn
FAILED tests/unit/test_preflight_engine.py::test_restricted_picklist_values_block
FAILED tests/unit/test_preflight_engine.py::test_multi_select_checks_each_part
FAILED tests/unit/test_preflight_engine.py::test_record_type_values_win_for_rows_of_that_record_type
FAILED tests/unit/test_preflight_engine.py::test_default_record_type_applies_to_rows_without_one
FAILED tests/unit/test_preflight_engine.py::test_record_type_ids_must_be_available
FAILED tests/unit/test_preflight_engine.py::test_dependent_picklists_from_describe
FAILED tests/unit/test_preflight_engine.py::test_dependent_picklist_with_a_checkbox_controller_and_restriction
FAILED tests/unit/test_preflight_engine.py::test_dependent_values_for_a_record_type
FAILED tests/unit/test_preflight_engine.py::test_dependent_with_controller_unmapped_is_not_checked
FAILED tests/unit/test_preflight_engine.py::test_constants_are_checked_for_every_row
FAILED tests/unit/test_preflight_engine.py::test_typed_columns_are_read_as_the_export_writes_them
FAILED tests/unit/test_preflight_engine.py::test_ready_rows_keep_lineage_columns_and_marks
FAILED tests/unit/test_preflight_engine.py::test_counts_are_sorted_worst_first
FAILED tests/unit/test_preflight_engine.py::test_diagnostics_are_sorted_and_repeatable
FAILED tests/unit/test_preflight_engine.py::test_mapping_findings_are_part_of_the_report
FAILED tests/unit/test_preflight_engine.py::test_object_mismatch_skips_value_checks
FAILED tests/unit/test_preflight_engine.py::test_a_file_without_lineage_is_refused
FAILED tests/security/test_preflight_keeps_no_values.py::test_planted_values_stay_in_the_table
```
