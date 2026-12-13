# INT-026 red run

Tests written before the code, Dec 13, 2026, at 7882145 plus the new tests and fixtures. The models in `core/mapping.py` were real; `parse_mapping`, `mapping_sha256`, `source_fingerprint`, `target_fingerprint`, `mapping_json_schema`, `suggest_mapping` and `check_mapping` raised `NotImplementedError`, and `FileKind.MAPPING` existed with no behaviour behind it, so the failures are about missing behaviour, not imports. Planted canary cases are listed by number, not by their made-up values. Run: `uv run pytest tests/unit/test_core_mapping.py tests/unit/test_mapping_engine.py tests/security/test_mapping_keeps_no_values.py tests/unit/test_recipe_schema.py tests/unit/test_cli_offline.py -k "mapping or Mapping or engine"`.

Result: 93 failed, 1 passed. 88 end in `NotImplementedError`. Four `dlpp validate --kind mapping` tests failed because the command still read every file as a recipe (wrong exit code, recipe keys in the result, `recipe_too_large` for a big mapping), and the published-schema test failed because `mapping.schema.json` did not exist. The one that passed is `test_worst_readiness`, which checks the readiness ordering the models already gave.

Two test changes after the red run, neither changing what a test means: the bad-mapping CLI test now expects an unknown key at location `<extra>` (the existing contract rule hides key names, since a key can be a value), and `tests/unit/test_core_validation.py` replaced its "recipe is the only kind" check with checks for the new mapping kind.

```
FAILED tests/unit/test_core_mapping.py::test_parse_insert_mapping
FAILED tests/unit/test_core_mapping.py::test_parse_upsert_mapping
FAILED tests/unit/test_core_mapping.py::test_parse_accepts_text
FAILED tests/unit/test_core_mapping.py::test_bad_file_lists_problems_by_kind
FAILED tests/unit/test_core_mapping.py::test_contract_refusals[change0]
FAILED tests/unit/test_core_mapping.py::test_contract_refusals[change1]
FAILED tests/unit/test_core_mapping.py::test_contract_refusals[change2]
FAILED tests/unit/test_core_mapping.py::test_contract_refusals[change3]
FAILED tests/unit/test_core_mapping.py::test_contract_refusals[change4]
FAILED tests/unit/test_core_mapping.py::test_contract_refusals[change5]
FAILED tests/unit/test_core_mapping.py::test_contract_refusals[change6]
FAILED tests/unit/test_core_mapping.py::test_contract_refusals[change7]
FAILED tests/unit/test_core_mapping.py::test_contract_refusals[change8]
FAILED tests/unit/test_core_mapping.py::test_contract_refusals[change9]
FAILED tests/unit/test_core_mapping.py::test_not_a_mapping_file[]
FAILED tests/unit/test_core_mapping.py::test_not_a_mapping_file[not json]
FAILED tests/unit/test_core_mapping.py::test_not_a_mapping_file[[]]
FAILED tests/unit/test_core_mapping.py::test_not_a_mapping_file[{"mapping_id": "a", "mapping_id": "b"}]
FAILED tests/unit/test_core_mapping.py::test_not_a_mapping_file[{"schema_version": NaN}]
FAILED tests/unit/test_core_mapping.py::test_not_a_mapping_file[\xff\xfe]
FAILED tests/unit/test_core_mapping.py::test_repeated_keys_are_refused
FAILED tests/unit/test_core_mapping.py::test_oversized_file_is_refused
FAILED tests/unit/test_core_mapping.py::test_hash_ignores_key_order_and_spacing
FAILED tests/unit/test_core_mapping.py::test_source_fingerprint_ignores_order
FAILED tests/unit/test_core_mapping.py::test_target_fingerprint_changes_with_field_flags
FAILED tests/unit/test_core_mapping.py::test_target_fingerprint_ignores_labels
FAILED tests/unit/test_core_mapping.py::test_json_schema_is_draft_2020_and_closed
FAILED tests/unit/test_core_mapping.py::test_mapping_is_frozen
FAILED tests/unit/test_mapping_engine.py::test_exact_api_name_ignores_case_spaces_and_suffix
FAILED tests/unit/test_mapping_engine.py::test_label_match
FAILED tests/unit/test_mapping_engine.py::test_alias_match
FAILED tests/unit/test_mapping_engine.py::test_alias_to_a_field_the_operation_cannot_write_is_ignored
FAILED tests/unit/test_mapping_engine.py::test_similar_name_with_a_fitting_type
FAILED tests/unit/test_mapping_engine.py::test_similar_name_with_the_wrong_type_is_not_suggested
FAILED tests/unit/test_mapping_engine.py::test_type_fit_on_exact_names[boolean-Active-True]
FAILED tests/unit/test_mapping_engine.py::test_type_fit_on_exact_names[text-Active-False]
FAILED tests/unit/test_mapping_engine.py::test_type_fit_on_exact_names[integer-Rating Score-True]
FAILED tests/unit/test_mapping_engine.py::test_type_fit_on_exact_names[decimal-Rating Score-True]
FAILED tests/unit/test_mapping_engine.py::test_type_fit_on_exact_names[date-Rating Score-False]
FAILED tests/unit/test_mapping_engine.py::test_type_fit_on_exact_names[text-Name-True]
FAILED tests/unit/test_mapping_engine.py::test_type_fit_on_exact_names[empty-Name-True]
FAILED tests/unit/test_mapping_engine.py::test_type_fit_on_exact_names[None-Active-True]
FAILED tests/unit/test_mapping_engine.py::test_far_names_are_not_suggested
FAILED tests/unit/test_mapping_engine.py::test_no_target_twice_and_best_wins
FAILED tests/unit/test_mapping_engine.py::test_read_only_and_unknown_access_fields_are_never_offered
FAILED tests/unit/test_mapping_engine.py::test_update_offers_id
FAILED tests/unit/test_mapping_engine.py::test_delete_offers_id_only
FAILED tests/unit/test_mapping_engine.py::test_suggestions_are_deterministic
FAILED tests/unit/test_mapping_engine.py::test_ready_insert
FAILED tests/unit/test_mapping_engine.py::test_object_mismatch
FAILED tests/unit/test_mapping_engine.py::test_blocking_findings[insert-fields0-columns0-expected0-extra0]
FAILED tests/unit/test_mapping_engine.py::test_blocking_findings[insert-fields1-columns1-expected1-extra1]
FAILED tests/unit/test_mapping_engine.py::test_blocking_findings[insert-fields2-columns2-expected2-extra2]
FAILED tests/unit/test_mapping_engine.py::test_blocking_findings[insert-fields3-columns3-expected3-extra3]
FAILED tests/unit/test_mapping_engine.py::test_blocking_findings[update-fields4-columns4-expected4-extra4]
FAILED tests/unit/test_mapping_engine.py::test_blocking_findings[insert-fields5-columns5-expected5-extra5]
FAILED tests/unit/test_mapping_engine.py::test_blocking_findings[upsert-fields6-columns6-expected6-extra6]
FAILED tests/unit/test_mapping_engine.py::test_blocking_findings[update-fields7-columns7-expected7-extra7]
FAILED tests/unit/test_mapping_engine.py::test_blocking_findings[delete-fields8-columns8-expected8-extra8]
FAILED tests/unit/test_mapping_engine.py::test_blocking_findings[upsert-fields9-columns9-expected9-extra9]
FAILED tests/unit/test_mapping_engine.py::test_blocking_findings[upsert-fields10-columns10-expected10-extra10]
FAILED tests/unit/test_mapping_engine.py::test_blocking_findings[upsert-fields11-columns11-expected11-extra11]
FAILED tests/unit/test_mapping_engine.py::test_blocking_findings[delete-fields12-columns12-expected12-extra12]
FAILED tests/unit/test_mapping_engine.py::test_blocking_findings[delete-fields13-columns13-expected13-extra13]
FAILED tests/unit/test_mapping_engine.py::test_blocking_findings[update-fields14-columns14-expected14-extra14]
FAILED tests/unit/test_mapping_engine.py::test_blocking_findings[upsert-fields15-columns15-expected15-extra15]
FAILED tests/unit/test_mapping_engine.py::test_blocking_findings[insert-fields16-columns16-expected16-extra16]
FAILED tests/unit/test_mapping_engine.py::test_blocking_findings[update-fields17-columns17-expected17-extra17]
FAILED tests/unit/test_mapping_engine.py::test_upsert_by_id_is_allowed
FAILED tests/unit/test_mapping_engine.py::test_clear_on_update_of_a_nillable_field_is_fine
FAILED tests/unit/test_mapping_engine.py::test_booleans_and_defaulted_fields_are_not_required
FAILED tests/unit/test_mapping_engine.py::test_case_owner_is_required_and_polymorphic
FAILED tests/unit/test_mapping_engine.py::test_unknown_access_and_type
FAILED tests/unit/test_mapping_engine.py::test_unmapped_and_excluded_columns
FAILED tests/unit/test_mapping_engine.py::test_stale_fingerprints
FAILED tests/unit/test_mapping_engine.py::test_blocked_beats_unknown_and_warning
FAILED tests/unit/test_mapping_engine.py::test_findings_are_in_a_stable_order
FAILED tests/security/test_mapping_keeps_no_values.py::test_contract_errors_never_quote_a_constant[planted0]
FAILED tests/security/test_mapping_keeps_no_values.py::test_contract_errors_never_quote_a_constant[planted1]
FAILED tests/security/test_mapping_keeps_no_values.py::test_contract_errors_never_quote_a_constant[planted2]
FAILED tests/security/test_mapping_keeps_no_values.py::test_contract_errors_never_quote_a_constant[planted3]
FAILED tests/security/test_mapping_keeps_no_values.py::test_contract_errors_never_quote_a_constant[planted4]
FAILED tests/security/test_mapping_keeps_no_values.py::test_contract_errors_never_quote_a_constant[planted5]
FAILED tests/security/test_mapping_keeps_no_values.py::test_contract_errors_never_quote_a_constant[planted6]
FAILED tests/security/test_mapping_keeps_no_values.py::test_contract_errors_never_quote_a_constant[planted7]
FAILED tests/security/test_mapping_keeps_no_values.py::test_contract_errors_never_quote_a_constant[planted8]
FAILED tests/security/test_mapping_keeps_no_values.py::test_contract_errors_never_quote_a_constant[planted9]
FAILED tests/security/test_mapping_keeps_no_values.py::test_findings_and_logs_never_hold_constants
FAILED tests/unit/test_recipe_schema.py::test_published_mapping_schema_matches_the_model
FAILED tests/unit/test_cli_offline.py::test_validate_a_good_mapping
FAILED tests/unit/test_cli_offline.py::test_validate_a_bad_mapping_exits_1_without_values
FAILED tests/unit/test_cli_offline.py::test_validate_a_recipe_as_a_mapping_reports_problems
FAILED tests/unit/test_cli_offline.py::test_validate_refuses_a_huge_mapping
```
