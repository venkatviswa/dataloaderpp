# INT-032 red run

Tests written before the code, Dec 15, 2026, at d442d73 plus the new tests. No stubs.

Run 1, over the new and changed test files: two modules fail to import:

```
E   ImportError: cannot import name 'PullOutcome' from 'dataloaderpp.application.schema' (/home/user/dlpp-repo/src/dataloaderpp/application/schema/__init__.py)
E   ImportError: cannot import name 'EnvironmentNotBoundError' from 'dataloaderpp.application.environments' (/home/user/dlpp-repo/src/dataloaderpp/application/environments/__init__.py)
ERROR tests/unit/test_schema_freshness.py
ERROR tests/unit/test_signin_connect.py
```

Run 2, the same files without the two that can't import: 20 failed, 59 passed (the existing cases), 2 errors:

```
=========================== short test summary info ============================
ERROR tests/unit/test_cli_reads.py::test_xref_build_writes_one_file_per_type
ERROR tests/unit/test_cli_reads.py::test_xref_build_needs_two_environments - ...
FAILED tests/unit/test_schema_cache.py::test_checked_at_is_the_save_time_and_touch_moves_it
FAILED tests/unit/test_schema_cache.py::test_touch_of_a_missing_entry_does_nothing
FAILED tests/unit/test_schema_cache.py::test_restamp_clears_every_folder_of_the_environment_only
FAILED tests/unit/test_schema_cache.py::test_stamp_holds_no_secret_and_is_owner_only
FAILED tests/unit/test_describe_client.py::test_conditional_describe_sends_if_modified_since
FAILED tests/unit/test_describe_client.py::test_conditional_describe_returns_a_changed_object
FAILED tests/unit/test_describe_client.py::test_conditional_describe_maps_failures
FAILED tests/unit/test_describe_client.py::test_conditional_describe_without_send_fetches_in_full
FAILED tests/unit/test_cli_reads.py::test_schema_pull_lists_objects - Asserti...
FAILED tests/unit/test_cli_reads.py::test_schema_pull_fetches_then_confirms_unchanged
FAILED tests/unit/test_cli_reads.py::test_schema_pull_refresh_fetches_in_full
FAILED tests/unit/test_cli_reads.py::test_schema_pull_text_says_the_age - Ass...
FAILED tests/unit/test_cli_reads.py::test_unknown_object_is_refused - Asserti...
FAILED tests/unit/test_cli_reads.py::test_identity_mismatch_blocks_before_any_read
FAILED tests/unit/test_cli_reads.py::test_mapping_check_reports_readiness - A...
FAILED tests/unit/test_cli_reads.py::test_mapping_check_blocks_a_missing_column
FAILED tests/unit/test_cli_reads.py::test_budget_estimate_within_budget - Ass...
FAILED tests/unit/test_cli_reads.py::test_budget_estimate_over_budget_exits_13
FAILED tests/unit/test_cli_parity.py::test_connected_reads_agree_with_the_services
FAILED tests/unit/test_cli_exit_codes.py::test_schema_errors_have_exit_codes
20 failed, 59 passed, 2 errors in 4.70s
```

Failure kinds: no such command (exit 2) for `schema`, `xref` and `budget`, and `mapping check`; `DescribeClient` has no `object_describe_since`; `bootstrap` has no `reference_reader` or `connected_reads`; `FileSchemaCache` has no `checked_at`, `touch`, `stamp` or `restamp`; no `EnvironmentNotBoundError`.

One test fixture was corrected after the red run, not weakened: `test_schema_freshness.py` used 18-character user IDs with a wrong checksum, which `SchemaKey` rightly refuses; they now come from `canonical_user_id`. `test_cli_parity.py` compared `mapped` with the engine's count; it now compares `mapped_columns`, the count, since `mapped` lists target fields.
