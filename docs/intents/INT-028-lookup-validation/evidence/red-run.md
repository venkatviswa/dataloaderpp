# INT-028 red run

Tests written before the code, Dec 13, 2026, at 44eda4f plus the new tests. The models and errors in `core/lookups.py` were real; `lookup_readiness`, `batches`, `check_lookups` and `SoqlRecordFinder` raised `NotImplementedError`, and the mapping entry had no `lookup` key yet. Run: `uv run pytest tests/unit/test_core_lookups.py tests/unit/test_lookup_engine.py tests/unit/test_soql_record_finder.py tests/security/test_lookups_keep_no_values.py tests/unit/test_core_mapping.py::test_lookup_entry_parses tests/unit/test_core_mapping.py::test_lookup_entry_refusals`.

Result: 78 failed, 7 passed. 52 end in `NotImplementedError`; 15 failed because a mapping with `lookup` was refused as an unknown key; the rest are connector tests that expected a typed error and got `NotImplementedError` from the constructor. The 7 that passed: `test_every_code_has_a_readiness` and `test_report_defaults` (the models already gave them), and the five `test_lookup_entry_refusals` cases, which passed for the wrong reason (any `lookup` key was refused) and now pass because each bad `lookup` is refused.

Changes after the red run, none changing what a test means: the key-invalid case uses `Account_Number__c` instead of `Name`, since the fixture marks `Name` as an ID-lookup field, which the intent allows as a key; three tests were added to cover a keyed lookup with no parent describe, a refused keyed query, and a 400 answer that is not a list.

```
FAILED tests/unit/test_core_lookups.py::test_readiness_is_the_worst_count[counts0-PASS_LOCAL]
FAILED tests/unit/test_core_lookups.py::test_readiness_is_the_worst_count[counts1-UNKNOWN]
FAILED tests/unit/test_core_lookups.py::test_readiness_is_the_worst_count[counts2-BLOCKED]
FAILED tests/unit/test_core_lookups.py::test_readiness_is_the_worst_count[counts3-PASS_LOCAL]
FAILED tests/unit/test_core_lookups.py::test_batches_keep_order_and_limits
FAILED tests/unit/test_core_lookups.py::test_batches_respect_the_character_limit
FAILED tests/unit/test_core_lookups.py::test_a_value_longer_than_the_limit_is_its_own_batch
FAILED tests/unit/test_core_lookups.py::test_no_values_no_batches
FAILED tests/unit/test_lookup_engine.py::test_ids_resolve_and_pass
FAILED tests/unit/test_lookup_engine.py::test_bad_ids_are_not_queried
FAILED tests/unit/test_lookup_engine.py::test_id_of_another_object
FAILED tests/unit/test_lookup_engine.py::test_id_not_found
FAILED tests/unit/test_lookup_engine.py::test_id_case_matters
FAILED tests/unit/test_lookup_engine.py::test_polymorphic_ids_pick_their_object_by_prefix
FAILED tests/unit/test_lookup_engine.py::test_keys_resolve_ignoring_case_once_per_distinct_value
FAILED tests/unit/test_lookup_engine.py::test_key_not_found
FAILED tests/unit/test_lookup_engine.py::test_ambiguous_key_blocks_every_row_using_it
FAILED tests/unit/test_lookup_engine.py::test_case_sensitive_key_tells_values_apart
FAILED tests/unit/test_lookup_engine.py::test_polymorphic_field_with_a_key
FAILED tests/unit/test_lookup_engine.py::test_lookup_on_a_field_that_is_not_a_reference
FAILED tests/unit/test_lookup_engine.py::test_lookup_object_not_a_parent
FAILED tests/unit/test_lookup_engine.py::test_lookup_key_must_be_a_text_external_id[Name]
FAILED tests/unit/test_lookup_engine.py::test_lookup_key_must_be_a_text_external_id[Missing__c]
FAILED tests/unit/test_lookup_engine.py::test_lookup_key_must_be_a_text_external_id[Num_Key__c]
FAILED tests/unit/test_lookup_engine.py::test_lookup_key_may_be_the_parent_id
FAILED tests/unit/test_lookup_engine.py::test_missing_parent_describe_leaves_rows_unchecked
FAILED tests/unit/test_lookup_engine.py::test_refused_query_leaves_that_field_unchecked_and_runs_the_rest
FAILED tests/unit/test_lookup_engine.py::test_other_query_failures_stop_the_check
FAILED tests/unit/test_lookup_engine.py::test_blanks_are_never_checked
FAILED tests/unit/test_lookup_engine.py::test_constants_are_checked_for_every_row
FAILED tests/unit/test_lookup_engine.py::test_record_type_and_other_fields_are_left_alone
FAILED tests/unit/test_lookup_engine.py::test_unknown_targets_and_missing_columns_are_left_to_the_mapping_check
FAILED tests/unit/test_lookup_engine.py::test_delete_checks_no_lookups
FAILED tests/unit/test_lookup_engine.py::test_queries_are_bounded_batches_in_sorted_order
FAILED tests/unit/test_lookup_engine.py::test_long_keys_respect_the_character_limit
FAILED tests/unit/test_lookup_engine.py::test_report_counts_sorted_worst_first
FAILED tests/unit/test_lookup_engine.py::test_diagnostics_are_sorted_typed_and_repeatable
FAILED tests/unit/test_lookup_engine.py::test_empty_diagnostics_file_is_written
FAILED tests/unit/test_lookup_engine.py::test_resolved_table_has_lineage_and_one_column_per_lookup
FAILED tests/unit/test_lookup_engine.py::test_a_file_without_lineage_is_refused
FAILED tests/unit/test_soql_record_finder.py::test_key_query_and_answer
FAILED tests/unit/test_soql_record_finder.py::test_id_query_returns_the_id_as_key
FAILED tests/unit/test_soql_record_finder.py::test_values_are_escaped_inside_quotes[O'Brien-'O\\'Brien']
FAILED tests/unit/test_soql_record_finder.py::test_values_are_escaped_inside_quotes[back\\slash-'back\\\\slash']
FAILED tests/unit/test_soql_record_finder.py::test_values_are_escaped_inside_quotes[x' OR Name != '-'x\\' OR Name != \\'']
FAILED tests/unit/test_soql_record_finder.py::test_values_are_escaped_inside_quotes[say "hi"-'say \\"hi\\"']
FAILED tests/unit/test_soql_record_finder.py::test_values_are_escaped_inside_quotes[line\nbreak\ttab\rret-'line\\nbreak\\ttab\\rret']
FAILED tests/unit/test_soql_record_finder.py::test_values_are_escaped_inside_quotes[100%_done-'100%_done']
FAILED tests/unit/test_soql_record_finder.py::test_pages_are_followed_on_the_same_query_path
FAILED tests/unit/test_soql_record_finder.py::test_pages_elsewhere_are_refused[https://evil.example.invalid/services/data/v62.0/query/01g-2000]
FAILED tests/unit/test_soql_record_finder.py::test_pages_elsewhere_are_refused[/services/data/v62.0/sobjects/Account/]
FAILED tests/unit/test_soql_record_finder.py::test_pages_elsewhere_are_refused[/services/data/v62.0/query/../sobjects]
FAILED tests/unit/test_soql_record_finder.py::test_pages_elsewhere_are_refused[//evil.example.invalid/x]
FAILED tests/unit/test_soql_record_finder.py::test_bad_names_are_refused_before_any_request[Bad Name-Id]
FAILED tests/unit/test_soql_record_finder.py::test_bad_names_are_refused_before_any_request[Account-Name, (SELECT Id FROM Contacts)]
FAILED tests/unit/test_soql_record_finder.py::test_bad_names_are_refused_before_any_request[Account-]
FAILED tests/unit/test_soql_record_finder.py::test_bad_names_are_refused_before_any_request[1Account-Id]
FAILED tests/unit/test_soql_record_finder.py::test_no_values_no_request
FAILED tests/unit/test_soql_record_finder.py::test_too_many_values_for_one_query
FAILED tests/unit/test_soql_record_finder.py::test_old_api_version_is_refused
FAILED tests/unit/test_soql_record_finder.py::test_failures_are_typed_and_never_quote_the_body_or_values[reply0-LookupAccessDeniedError]
FAILED tests/unit/test_soql_record_finder.py::test_failures_are_typed_and_never_quote_the_body_or_values[reply1-LookupAccessDeniedError]
FAILED tests/unit/test_soql_record_finder.py::test_failures_are_typed_and_never_quote_the_body_or_values[reply2-LookupAccessDeniedError]
FAILED tests/unit/test_soql_record_finder.py::test_failures_are_typed_and_never_quote_the_body_or_values[reply3-LookupAccessDeniedError]
FAILED tests/unit/test_soql_record_finder.py::test_failures_are_typed_and_never_quote_the_body_or_values[reply4-LookupQueryError]
FAILED tests/unit/test_soql_record_finder.py::test_failures_are_typed_and_never_quote_the_body_or_values[reply5-LookupQueryError]
FAILED tests/unit/test_soql_record_finder.py::test_failures_are_typed_and_never_quote_the_body_or_values[reply6-LookupQueryError]
FAILED tests/unit/test_soql_record_finder.py::test_bad_answers_are_refused[not json]
FAILED tests/unit/test_soql_record_finder.py::test_bad_answers_are_refused[[]]
FAILED tests/unit/test_soql_record_finder.py::test_bad_answers_are_refused[{"done": true}]
FAILED tests/unit/test_soql_record_finder.py::test_bad_answers_are_refused[{"done": true, "records": [{"Legacy_Key__c": "K-1"}]}]
FAILED tests/unit/test_soql_record_finder.py::test_bad_answers_are_refused[{"done": true, "records": [{"Id": "short", "Legacy_Key__c": "K-1"}]}]
FAILED tests/unit/test_soql_record_finder.py::test_bad_answers_are_refused[{"done": true, "records": [{"Id": "001Dn0000000Ac1AAA", "Legacy_Key__c": 5}]}]
FAILED tests/unit/test_soql_record_finder.py::test_bad_answers_are_refused[{"done": true, "records": [{"Id": "001Dn0000000Ac1AAA"}]}]
FAILED tests/unit/test_soql_record_finder.py::test_bad_answers_are_refused[{"done": false, "records": []}]
FAILED tests/security/test_lookups_keep_no_values.py::test_planted_values_stay_in_the_table
FAILED tests/security/test_lookups_keep_no_values.py::test_connector_errors_hold_no_values
FAILED tests/unit/test_core_mapping.py::test_lookup_entry_parses
```
