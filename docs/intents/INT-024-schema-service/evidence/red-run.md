# INT-024 red run

Tests written before the code, Dec 13, 2026, at dbab58b plus the new tests and fixtures, with every new function stubbed to raise `NotImplementedError` (models, errors and ports were real) so that the failures are about missing behaviour, not imports. Run: `uv run pytest tests/unit/test_core_schema.py tests/unit/test_schema_parse.py tests/unit/test_describe_client.py tests/unit/test_schema_service.py tests/unit/test_schema_cache.py tests/security/test_schema_errors_have_no_values.py`.

Result: 116 failed, 3 passed, 33 errors. All 149 failures and errors end in `NotImplementedError`. The three that passed check things the stubs already gave: the minimum version constant, extra keys refused by the frozen model, and the client class having no write method. The errors are fixture set-up calling the stubbed parser.

After the red run the two synthetic record type IDs in the fixtures were found to be 17 characters, so the parser refused them; they were lengthened to 18 (`012Dn0000000SynAAA`, `012Dn0000000OldAAA`) before the code commit, and the listing below shows them as corrected. No test's meaning changed.

```
ERROR tests/unit/test_core_schema.py::test_missing_access_flag_stays_unknown
ERROR tests/unit/test_core_schema.py::test_field_lookup_is_case_insensitive
ERROR tests/unit/test_core_schema.py::test_unknown_field_error_does_not_name_it
ERROR tests/unit/test_core_schema.py::test_polymorphic_lookup
ERROR tests/unit/test_core_schema.py::test_dependent_values_from_describe[Customer-expected0]
ERROR tests/unit/test_core_schema.py::test_dependent_values_from_describe[Partner-expected1]
ERROR tests/unit/test_core_schema.py::test_dependent_values_from_describe[Prospect-expected2]
ERROR tests/unit/test_core_schema.py::test_dependent_values_from_describe[Former-expected3]
ERROR tests/unit/test_core_schema.py::test_dependent_values_from_describe[No Such Value-expected4]
ERROR tests/unit/test_core_schema.py::test_inactive_dependent_values_are_left_out
ERROR tests/unit/test_core_schema.py::test_checkbox_controller_uses_false_then_true
ERROR tests/unit/test_core_schema.py::test_checkbox_controller_reads_text_booleans
ERROR tests/unit/test_core_schema.py::test_dependent_values_for_a_record_type[Partner-expected0]
ERROR tests/unit/test_core_schema.py::test_dependent_values_for_a_record_type[Prospect-expected1]
ERROR tests/unit/test_core_schema.py::test_dependent_values_for_a_record_type[Customer-expected2]
ERROR tests/unit/test_core_schema.py::test_record_type_without_the_field_falls_back_to_describe
ERROR tests/unit/test_core_schema.py::test_non_dependent_field_is_refused
ERROR tests/unit/test_core_schema.py::test_unknown_metadata_warnings
ERROR tests/unit/test_core_schema.py::test_warnings_are_plain_contracts
ERROR tests/unit/test_schema_service.py::test_objects_are_fetched_once_then_cached
ERROR tests/unit/test_schema_service.py::test_refresh_fetches_again
ERROR tests/unit/test_schema_service.py::test_describe_is_cached_by_object
ERROR tests/unit/test_schema_service.py::test_describe_cache_entry_ignores_name_case
ERROR tests/unit/test_schema_service.py::test_cache_entries_are_named_as_documented
ERROR tests/unit/test_schema_service.py::test_damaged_cache_entry_is_fetched_again
ERROR tests/unit/test_schema_service.py::test_cache_entry_for_another_object_is_not_trusted
ERROR tests/unit/test_schema_service.py::test_picklists_need_a_known_record_type
ERROR tests/unit/test_schema_service.py::test_picklists_for_an_inactive_record_type_are_refused
ERROR tests/unit/test_schema_service.py::test_dependent_values_with_and_without_record_type
ERROR tests/unit/test_schema_service.py::test_unknown_metadata_through_the_service
ERROR tests/unit/test_schema_service.py::test_clear_cache_counts_entries
ERROR tests/unit/test_schema_service.py::test_missing_object_is_passed_on
ERROR tests/unit/test_schema_service.py::test_logs_carry_counts_not_names
FAILED tests/unit/test_core_schema.py::test_api_version_accepts_major_dot_zero[60.0]
FAILED tests/unit/test_core_schema.py::test_api_version_accepts_major_dot_zero[62.0]
FAILED tests/unit/test_core_schema.py::test_api_version_accepts_major_dot_zero[100.0]
FAILED tests/unit/test_core_schema.py::test_api_version_refuses_other_shapes[62]
FAILED tests/unit/test_core_schema.py::test_api_version_refuses_other_shapes[v62.0]
FAILED tests/unit/test_core_schema.py::test_api_version_refuses_other_shapes[62.1]
FAILED tests/unit/test_core_schema.py::test_api_version_refuses_other_shapes[6.0]
FAILED tests/unit/test_core_schema.py::test_api_version_refuses_other_shapes[1000.0]
FAILED tests/unit/test_core_schema.py::test_api_version_refuses_other_shapes[]
FAILED tests/unit/test_core_schema.py::test_api_version_refuses_other_shapes[ 62.0]
FAILED tests/unit/test_core_schema.py::test_api_version_refuses_other_shapes[062.0]
FAILED tests/unit/test_core_schema.py::test_api_versions_order_by_number
FAILED tests/unit/test_core_schema.py::test_choose_api_version_takes_highest_at_or_below_pinned[available0-62.0-62.0]
FAILED tests/unit/test_core_schema.py::test_choose_api_version_takes_highest_at_or_below_pinned[available1-61.0-61.0]
FAILED tests/unit/test_core_schema.py::test_choose_api_version_takes_highest_at_or_below_pinned[available2-62.0-61.0]
FAILED tests/unit/test_core_schema.py::test_choose_api_version_takes_highest_at_or_below_pinned[available3-64.0-62.0]
FAILED tests/unit/test_core_schema.py::test_choose_api_version_takes_highest_at_or_below_pinned[available4-62.0-61.0]
FAILED tests/unit/test_core_schema.py::test_choose_api_version_refuses_below_minimum[available0-62.0]
FAILED tests/unit/test_core_schema.py::test_choose_api_version_refuses_below_minimum[available1-59.0]
FAILED tests/unit/test_core_schema.py::test_choose_api_version_refuses_below_minimum[available2-62.0]
FAILED tests/unit/test_core_schema.py::test_schema_key_checks_ids_and_version
FAILED tests/unit/test_core_schema.py::test_decode_valid_for_reads_most_significant_bit_first[gA==-expected0]
FAILED tests/unit/test_core_schema.py::test_decode_valid_for_reads_most_significant_bit_first[QA==-expected1]
FAILED tests/unit/test_core_schema.py::test_decode_valid_for_reads_most_significant_bit_first[IA==-expected2]
FAILED tests/unit/test_core_schema.py::test_decode_valid_for_reads_most_significant_bit_first[4A==-expected3]
FAILED tests/unit/test_core_schema.py::test_decode_valid_for_reads_most_significant_bit_first[8A==-expected4]
FAILED tests/unit/test_core_schema.py::test_decode_valid_for_reads_most_significant_bit_first[AIA=-expected5]
FAILED tests/unit/test_core_schema.py::test_decode_valid_for_reads_most_significant_bit_first[AAE=-expected6]
FAILED tests/unit/test_core_schema.py::test_decode_valid_for_reads_most_significant_bit_first[-expected7]
FAILED tests/unit/test_core_schema.py::test_decode_valid_for_refuses_damaged_bitmaps[@@@]
FAILED tests/unit/test_core_schema.py::test_decode_valid_for_refuses_damaged_bitmaps[gA=]
FAILED tests/unit/test_core_schema.py::test_decode_valid_for_refuses_damaged_bitmaps[bitmap2]
FAILED tests/unit/test_core_schema.py::test_unknown_object_access_is_warned
FAILED tests/unit/test_schema_parse.py::test_versions
FAILED tests/unit/test_schema_parse.py::test_versions_skip_entries_without_a_version
FAILED tests/unit/test_schema_parse.py::test_global_describe
FAILED tests/unit/test_schema_parse.py::test_object_describe_fields
FAILED tests/unit/test_schema_parse.py::test_default_values_are_json_text
FAILED tests/unit/test_schema_parse.py::test_picklist_entries
FAILED tests/unit/test_schema_parse.py::test_record_types_and_children
FAILED tests/unit/test_schema_parse.py::test_unknown_field_type_is_kept_as_is
FAILED tests/unit/test_schema_parse.py::test_unknown_keys_are_ignored
FAILED tests/unit/test_schema_parse.py::test_picklist_values_for_a_record_type
FAILED tests/unit/test_schema_parse.py::test_controller_values_are_ordered_by_index
FAILED tests/unit/test_schema_parse.py::test_damaged_describe_is_refused_without_quoting[]
FAILED tests/unit/test_schema_parse.py::test_damaged_describe_is_refused_without_quoting[not json]
FAILED tests/unit/test_schema_parse.py::test_damaged_describe_is_refused_without_quoting[[1, 2]
FAILED tests/unit/test_schema_parse.py::test_damaged_describe_is_refused_without_quoting[{"fields": ["ACME-CANARY-ACCOUNT-7731"]}]
FAILED tests/unit/test_schema_parse.py::test_damaged_describe_is_refused_without_quoting[{"name": "ACME-CANARY-ACCOUNT-7731", "label": "x", "fields": []}]
FAILED tests/unit/test_schema_parse.py::test_damaged_describe_is_refused_without_quoting[["ACME-CANARY-ACCOUNT-7731"]]
FAILED tests/unit/test_schema_parse.py::test_damaged_describe_is_refused_without_quoting[{"name": "Account", "label": "A", "fields": [{"name": "X"}]}]
FAILED tests/unit/test_schema_parse.py::test_damaged_describe_is_refused_without_quoting[\xff\xfeACME-CANARY-ACCOUNT-7731]
FAILED tests/unit/test_schema_parse.py::test_every_parser_refuses_damaged_json[parse_versions]
FAILED tests/unit/test_schema_parse.py::test_every_parser_refuses_damaged_json[parse_global_describe]
FAILED tests/unit/test_schema_parse.py::test_every_parser_refuses_damaged_json[parse_object_describe]
FAILED tests/unit/test_schema_parse.py::test_every_parser_refuses_damaged_json[<lambda>]
FAILED tests/unit/test_schema_parse.py::test_oversized_response_is_refused_before_parsing
FAILED tests/unit/test_schema_parse.py::test_picklist_record_type_mismatch_is_refused
FAILED tests/unit/test_describe_client.py::test_global_describe_path
FAILED tests/unit/test_describe_client.py::test_object_describe_path
FAILED tests/unit/test_describe_client.py::test_picklists_path
FAILED tests/unit/test_describe_client.py::test_client_refuses_versions_below_minimum
FAILED tests/unit/test_describe_client.py::test_names_are_checked_before_any_request[../Account]
FAILED tests/unit/test_describe_client.py::test_names_are_checked_before_any_request[Account/describe]
FAILED tests/unit/test_describe_client.py::test_names_are_checked_before_any_request[Acc ount]
FAILED tests/unit/test_describe_client.py::test_names_are_checked_before_any_request[Account?x=1]
FAILED tests/unit/test_describe_client.py::test_names_are_checked_before_any_request[]
FAILED tests/unit/test_describe_client.py::test_names_are_checked_before_any_request[1Account]
FAILED tests/unit/test_describe_client.py::test_names_are_checked_before_any_request[\xc4x]
FAILED tests/unit/test_describe_client.py::test_names_are_checked_before_any_request[aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa]
FAILED tests/unit/test_describe_client.py::test_record_type_ids_are_checked[001AAAAAAAAAAAAAAA]
FAILED tests/unit/test_describe_client.py::test_record_type_ids_are_checked[012../../x]
FAILED tests/unit/test_describe_client.py::test_record_type_ids_are_checked[]
FAILED tests/unit/test_describe_client.py::test_record_type_ids_are_checked[012AAAAAAAAAAAAAAAAAAAA]
FAILED tests/unit/test_describe_client.py::test_http_failures_are_typed_and_quote_nothing[404-SchemaObjectNotFoundError]
FAILED tests/unit/test_describe_client.py::test_http_failures_are_typed_and_quote_nothing[401-SchemaAccessDeniedError]
FAILED tests/unit/test_describe_client.py::test_http_failures_are_typed_and_quote_nothing[403-SchemaAccessDeniedError]
FAILED tests/unit/test_describe_client.py::test_http_failures_are_typed_and_quote_nothing[500-SchemaFetchError]
FAILED tests/unit/test_describe_client.py::test_http_failures_are_typed_and_quote_nothing[503-SchemaFetchError]
FAILED tests/unit/test_describe_client.py::test_http_failures_are_typed_and_quote_nothing[302-SchemaFetchError]
FAILED tests/unit/test_describe_client.py::test_http_failures_are_typed_and_quote_nothing[400-SchemaFetchError]
FAILED tests/unit/test_describe_client.py::test_client_only_gets
FAILED tests/unit/test_schema_service.py::test_service_refuses_versions_below_minimum
FAILED tests/unit/test_schema_cache.py::test_cache_lives_in_the_data_folder
FAILED tests/unit/test_schema_cache.py::test_round_trip
FAILED tests/unit/test_schema_cache.py::test_paths_hold_ids_only
FAILED tests/unit/test_schema_cache.py::test_keys_are_kept_apart
FAILED tests/unit/test_schema_cache.py::test_clear_removes_one_key_only
FAILED tests/unit/test_schema_cache.py::test_save_replaces_and_leaves_no_temp_files
FAILED tests/unit/test_schema_cache.py::test_files_are_owner_only
FAILED tests/unit/test_schema_cache.py::test_oversized_entry_is_ignored_on_load
FAILED tests/unit/test_schema_cache.py::test_unreadable_entry_counts_as_missing
FAILED tests/unit/test_schema_cache.py::test_oversized_save_is_refused
FAILED tests/unit/test_schema_cache.py::test_odd_entry_names_are_refused[]
FAILED tests/unit/test_schema_cache.py::test_odd_entry_names_are_refused[../global]
FAILED tests/unit/test_schema_cache.py::test_odd_entry_names_are_refused[/etc/passwd]
FAILED tests/unit/test_schema_cache.py::test_odd_entry_names_are_refused[object/a b]
FAILED tests/unit/test_schema_cache.py::test_odd_entry_names_are_refused[entry4]
FAILED tests/unit/test_schema_cache.py::test_symlinked_key_folder_is_not_followed
FAILED tests/security/test_schema_errors_have_no_values.py::test_parse_errors_never_quote_the_body[00D5g00000CANARY!AQ0AQCanaryAccessTokenValue.0123456789abcdef]
FAILED tests/security/test_schema_errors_have_no_values.py::test_parse_errors_never_quote_the_body[5Aep861CanaryRefreshTokenValue0123456789ABCDEFGHIJ]
FAILED tests/security/test_schema_errors_have_no_values.py::test_parse_errors_never_quote_the_body[CanaryClientSecret9F8E7D6C5B4A]
FAILED tests/security/test_schema_errors_have_no_values.py::test_parse_errors_never_quote_the_body[eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJjYW5hcnkifQ.Q2FuYXJ5U2lnbmF0dXJl]
FAILED tests/security/test_schema_errors_have_no_values.py::test_parse_errors_never_quote_the_body[00D5g00000OTHERX!AQ4AQUnregisteredSessionCanary.zzzz]
FAILED tests/security/test_schema_errors_have_no_values.py::test_parse_errors_never_quote_the_body[Canary Q. Personfield]
FAILED tests/security/test_schema_errors_have_no_values.py::test_parse_errors_never_quote_the_body[canary.personfield@example.invalid]
FAILED tests/security/test_schema_errors_have_no_values.py::test_parse_errors_never_quote_the_body[+1-555-0100-9137]
FAILED tests/security/test_schema_errors_have_no_values.py::test_parse_errors_never_quote_the_body[1 Canary Lane, Nowhereville]
FAILED tests/security/test_schema_errors_have_no_values.py::test_parse_errors_never_quote_the_body[ACME-CANARY-ACCOUNT-7731]
FAILED tests/security/test_schema_errors_have_no_values.py::test_http_errors_never_quote_names_or_body[400]
FAILED tests/security/test_schema_errors_have_no_values.py::test_http_errors_never_quote_names_or_body[401]
FAILED tests/security/test_schema_errors_have_no_values.py::test_http_errors_never_quote_names_or_body[403]
FAILED tests/security/test_schema_errors_have_no_values.py::test_http_errors_never_quote_names_or_body[404]
FAILED tests/security/test_schema_errors_have_no_values.py::test_http_errors_never_quote_names_or_body[500]
FAILED tests/security/test_schema_errors_have_no_values.py::test_dependent_lookup_errors_never_quote_values
FAILED tests/security/test_schema_errors_have_no_values.py::test_cache_paths_hold_no_names
```
