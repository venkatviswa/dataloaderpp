"""Exit codes (INT-008, CLI-07, ADR-0020): the one place an error becomes an exit code.

Profile A's 0 to 4 are kept; 10 and up are the distinct outcomes CLI-07 names. Changing a
value is a breaking change for every script and CI job that calls `dlpp`.
"""

from __future__ import annotations

from enum import IntEnum


class ExitCode(IntEnum):
    """Every exit code `dlpp` can return."""

    SUCCESS = 0
    FINDINGS = 1  # it ran and found problems
    USAGE = 2  # unknown option, bad argument; Click's own code
    REFUSED = 3  # a precondition failed and nothing was changed
    INTERNAL = 4  # an unexpected error
    VALIDATION_BLOCKED = 10
    PRIVACY_GATE_BLOCKED = 11
    IDENTITY_MISMATCH = 12
    BUDGET_BLOCKED = 13
    APPROVAL_REQUIRED = 14
    PARTIAL = 20
    UNKNOWN_OUTCOME = 21


#: Exit code for each typed error, by its stable ``code``. A test checks every
#: ``DataLoaderError`` subclass in the package (but the window) appears here.
EXIT_FOR_ERROR: dict[str, ExitCode] = {
    "dataloader_error": ExitCode.INTERNAL,
    "contract_invalid": ExitCode.REFUSED,
    "job_transition_invalid": ExitCode.INTERNAL,
    "approval_mismatch": ExitCode.APPROVAL_REQUIRED,
    "setting_invalid": ExitCode.USAGE,
    "registry_conflict": ExitCode.REFUSED,
    "registry_not_found": ExitCode.REFUSED,
    "registry_archived": ExitCode.REFUSED,
    "secure_store_unavailable": ExitCode.REFUSED,
    "profile_secret": ExitCode.REFUSED,
    "profile_not_signed_in": ExitCode.REFUSED,
    "registry_version": ExitCode.INTERNAL,
    "workspace_not_found": ExitCode.REFUSED,
    "workspace_scope": ExitCode.REFUSED,
    "workspace_mismatch": ExitCode.REFUSED,
    # 0.4.0 review (ENV-09): an org read into another client's or an Unassigned workspace.
    "workspace_environment_mismatch": ExitCode.REFUSED,
    "workspace_version": ExitCode.INTERNAL,
    "artifact_not_found": ExitCode.REFUSED,
    "artifact_exists": ExitCode.REFUSED,
    "artifact_integrity": ExitCode.REFUSED,
    "artifact_staging": ExitCode.REFUSED,
    # INT-147: strict privacy needs a volume confirmed encrypted, and a sealed workspace
    # needs its data key from the keyring.
    "strict_volume_not_encrypted": ExitCode.REFUSED,
    "workspace_key_missing": ExitCode.REFUSED,
    "csv_malformed": ExitCode.REFUSED,
    "csv_encoding": ExitCode.REFUSED,
    # INT-121: only the window cancels an import; nothing was stored.
    "import_cancelled": ExitCode.REFUSED,
    "csv_empty": ExitCode.REFUSED,
    "csv_reserved_column": ExitCode.REFUSED,
    "xlsx_invalid": ExitCode.REFUSED,
    "xlsx_too_large": ExitCode.REFUSED,
    "xlsx_sheet_not_found": ExitCode.REFUSED,
    "xlsx_empty_sheet": ExitCode.REFUSED,
    "xlsx_reserved_column": ExitCode.REFUSED,
    "parquet_invalid": ExitCode.REFUSED,
    "parquet_too_large": ExitCode.REFUSED,
    "parquet_unsupported_column": ExitCode.REFUSED,
    "parquet_reserved_column": ExitCode.REFUSED,
    "resource_low": ExitCode.REFUSED,
    "profile_not_a_table": ExitCode.REFUSED,
    "privacy_custom_rule_invalid": ExitCode.REFUSED,
    "privacy_sensitivity_not_cached": ExitCode.REFUSED,
    "privacy_policy_invalid": ExitCode.REFUSED,
    "privacy_scan_not_for_table": ExitCode.REFUSED,
    "privacy_mask_key_missing": ExitCode.REFUSED,
    "privacy_mask_key_exists": ExitCode.REFUSED,
    "privacy_mask_key_damaged": ExitCode.REFUSED,
    "privacy_fixture_missing": ExitCode.REFUSED,
    "privacy_fixture_exhausted": ExitCode.REFUSED,
    "privacy_mask_rule_unusable": ExitCode.REFUSED,
    "privacy_mask_plan_incomplete": ExitCode.REFUSED,
    "privacy_fixture_file_invalid": ExitCode.REFUSED,
    "privacy_mask_coverage_required": ExitCode.REFUSED,
    "privacy_mask_client_required": ExitCode.REFUSED,
    "privacy_mask_identity_missing": ExitCode.REFUSED,
    "privacy_mask_domain_exhausted": ExitCode.REFUSED,
    "privacy_mask_truncation": ExitCode.REFUSED,
    "privacy_mask_collision": ExitCode.REFUSED,
    "privacy_gate_input": ExitCode.REFUSED,
    "privacy_gate_blocked": ExitCode.VALIDATION_BLOCKED,
    "privacy_gate_review_required": ExitCode.REFUSED,
    "privacy_gate_draft_policy": ExitCode.REFUSED,
    "privacy_starter_not_found": ExitCode.USAGE,
    "privacy_starter_target_exists": ExitCode.REFUSED,
    "privacy_client_policy_missing": ExitCode.REFUSED,
    "privacy_client_policy_exists": ExitCode.REFUSED,
    "privacy_gate_stale": ExitCode.REFUSED,
    "transform_blocked": ExitCode.VALIDATION_BLOCKED,
    "transform_duplicate_conflict": ExitCode.VALIDATION_BLOCKED,
    "transform_duplicate_check": ExitCode.INTERNAL,
    "recipe_blocked": ExitCode.VALIDATION_BLOCKED,
    "recipe_too_large": ExitCode.REFUSED,
    "mapping_too_large": ExitCode.REFUSED,
    "mapping_headers_missing": ExitCode.REFUSED,
    "mapping_import_too_large": ExitCode.REFUSED,
    "mapping_out_exists": ExitCode.REFUSED,
    # INT-033: plans and approvals. A changed plan or a wrong confirmation needs a new
    # approval, so both exit as approval required.
    "environment_read_only": ExitCode.REFUSED,
    "plan_not_found": ExitCode.REFUSED,
    "plan_target_mismatch": ExitCode.REFUSED,
    "plan_not_a_table": ExitCode.REFUSED,
    "plan_integrity": ExitCode.REFUSED,
    "confirmation_mismatch": ExitCode.APPROVAL_REQUIRED,
    "production_not_acknowledged": ExitCode.APPROVAL_REQUIRED,
    "plan_changed": ExitCode.APPROVAL_REQUIRED,
    "load_settings_invalid": ExitCode.REFUSED,
    "time_zone_unknown": ExitCode.REFUSED,
    "serialization_mapping_invalid": ExitCode.REFUSED,
    "serialization_table_invalid": ExitCode.REFUSED,
    "serialization_value_invalid": ExitCode.VALIDATION_BLOCKED,
    "payload_column_excluded": ExitCode.REFUSED,
    "reference_unsupported": ExitCode.REFUSED,
    "row_too_large_for_job": ExitCode.REFUSED,
    "routing_input_invalid": ExitCode.REFUSED,
    "limits_unavailable": ExitCode.REFUSED,
    "limits_response_invalid": ExitCode.REFUSED,
    "limits_access_denied": ExitCode.REFUSED,
    "limits_fetch_failed": ExitCode.REFUSED,
    "budget_blocked": ExitCode.BUDGET_BLOCKED,
    "budget_dropped": ExitCode.BUDGET_BLOCKED,
    "scenario_too_large": ExitCode.REFUSED,
    "advice_target_exists": ExitCode.REFUSED,
    # INT-135: `dlpp fake`. A bad row count, seed or locale is a usage error; an object with
    # nothing that can be made up stores nothing.
    "fake_data_request_invalid": ExitCode.USAGE,
    "fake_data_nothing_to_fill": ExitCode.REFUSED,
    # INT-123: `dlpp query`. A query that can't be read as one SELECT, or one Bulk can't
    # run, is a usage error; a refusal from the org, or the row cap, changed nothing.
    "soql_input_invalid": ExitCode.USAGE,
    "soql_not_a_query": ExitCode.USAGE,
    "soql_writes": ExitCode.USAGE,
    "soql_bulk_unsupported": ExitCode.USAGE,
    "soql_refused": ExitCode.REFUSED,
    "soql_access_denied": ExitCode.REFUSED,
    "soql_response_invalid": ExitCode.REFUSED,
    "soql_row_cap": ExitCode.REFUSED,
    "soql_cancelled": ExitCode.REFUSED,
    "bulk_query_input_invalid": ExitCode.REFUSED,
    "bulk_query_refused": ExitCode.REFUSED,
    "bulk_query_access_denied": ExitCode.REFUSED,
    "bulk_query_fetch_failed": ExitCode.REFUSED,
    "bulk_query_failed": ExitCode.REFUSED,
    "bulk_query_aborted": ExitCode.REFUSED,
    "bulk_query_timeout": ExitCode.REFUSED,
    "bulk_query_response_invalid": ExitCode.REFUSED,
    "bulk_query_incomplete": ExitCode.REFUSED,
    "job_not_found": ExitCode.REFUSED,
    "job_already_submitted": ExitCode.REFUSED,
    "job_running": ExitCode.REFUSED,
    # INT-127: a lost Bulk job whose rows may have gone is never marked as not sent.
    "rows_may_have_gone": ExitCode.REFUSED,
    # INT-066: one approval starts one job; sending again needs a new approval.
    "approval_used": ExitCode.APPROVAL_REQUIRED,
    "payload_changed": ExitCode.APPROVAL_REQUIRED,
    "job_not_sendable": ExitCode.REFUSED,
    "job_conflict": ExitCode.REFUSED,
    "job_record_invalid": ExitCode.REFUSED,
    "job_result_not_collecting": ExitCode.REFUSED,
    "collections_input_invalid": ExitCode.REFUSED,
    "collections_refused": ExitCode.REFUSED,
    "collections_access_denied": ExitCode.REFUSED,
    "collections_outcome_unknown": ExitCode.REFUSED,
    "bulk_ingest_error": ExitCode.REFUSED,
    "bulk_ingest_input_invalid": ExitCode.REFUSED,
    "bulk_ingest_refused": ExitCode.REFUSED,
    "bulk_ingest_access_denied": ExitCode.REFUSED,
    "bulk_ingest_no_answer": ExitCode.REFUSED,
    "bulk_ingest_result_too_large": ExitCode.REFUSED,
    "bulk_ingest_still_running": ExitCode.REFUSED,
    "reconcile_input_invalid": ExitCode.REFUSED,
    "reconcile_file_unreadable": ExitCode.REFUSED,
    "reconcile_table_invalid": ExitCode.REFUSED,
    "reconcile_job_not_ended": ExitCode.REFUSED,
    "reconcile_nothing_to_retry": ExitCode.REFUSED,
    "reconcile_upload_changed": ExitCode.REFUSED,
    "recipe_not_found": ExitCode.REFUSED,
    "recipe_step_not_found": ExitCode.REFUSED,
    "recipe_step_exists": ExitCode.REFUSED,
    "transform_skip_not_authorized": ExitCode.APPROVAL_REQUIRED,
    "transform_not_a_table": ExitCode.REFUSED,
    "transform_column_missing": ExitCode.REFUSED,
    "transform_column_exists": ExitCode.REFUSED,
    "transform_column_type": ExitCode.REFUSED,
    "transform_fill_type": ExitCode.REFUSED,
    "transform_bad_zone": ExitCode.REFUSED,
    "transform_bad_pattern": ExitCode.REFUSED,
    "export_not_a_table": ExitCode.REFUSED,
    "export_target_exists": ExitCode.REFUSED,
    "export_folder_missing": ExitCode.REFUSED,
    "export_no_columns": ExitCode.REFUSED,
    "export_column_type": ExitCode.REFUSED,
    "diff_not_a_table": ExitCode.REFUSED,
    "diff_lineage": ExitCode.REFUSED,
    # INT-030: translation tables. A stale table needs a new build and a new plan.
    "xref_overrides_too_large": ExitCode.REFUSED,
    "xref_override_invalid": ExitCode.REFUSED,
    "xref_not_a_table": ExitCode.REFUSED,
    "xref_access_denied": ExitCode.REFUSED,
    "xref_query_failed": ExitCode.REFUSED,
    "xref_response_invalid": ExitCode.REFUSED,
    "xref_name_invalid": ExitCode.REFUSED,
    "translation_stale": ExitCode.REFUSED,
    "default_owner_invalid": ExitCode.REFUSED,
    "default_owner_not_allowed": ExitCode.REFUSED,
    # INT-021: sign-in and org verification. A sign-in that reached the wrong org, user or
    # type exits 12 (ADR-0020); a sign-in that could not be made refuses.
    "org_type_mismatch": ExitCode.IDENTITY_MISMATCH,
    "org_binding_mismatch": ExitCode.IDENTITY_MISMATCH,
    "profile_user_mismatch": ExitCode.IDENTITY_MISMATCH,
    "duplicate_org_binding": ExitCode.IDENTITY_MISMATCH,
    "binding_not_confirmed": ExitCode.REFUSED,
    "sign_in_method_not_built": ExitCode.REFUSED,
    "no_connection_profile": ExitCode.REFUSED,
    "sf_cli_not_found": ExitCode.REFUSED,
    "sf_cli_version": ExitCode.REFUSED,
    "sf_cli_no_sign_in": ExitCode.REFUSED,
    "sf_cli_sign_in_expired": ExitCode.REFUSED,
    "connected_app_blocked": ExitCode.REFUSED,
    "sf_cli_failed": ExitCode.REFUSED,
    "salesforce_host_refused": ExitCode.REFUSED,
    "salesforce_reply_invalid": ExitCode.REFUSED,
    "salesforce_reply_too_large": ExitCode.REFUSED,
    "salesforce_auth_failed": ExitCode.REFUSED,
    "salesforce_unreachable": ExitCode.REFUSED,
    # INT-022: browser sign-in (PKCE)
    "signin_refused": ExitCode.REFUSED,
    "signin_redirect_invalid": ExitCode.REFUSED,
    "signin_no_redirect": ExitCode.REFUSED,
    "signin_port_busy": ExitCode.REFUSED,
    "signin_no_consumer_key": ExitCode.REFUSED,
    "signin_expired": ExitCode.REFUSED,
    "api_version_unsupported": ExitCode.REFUSED,
    # INT-032: connected reads. Metadata that can't be read refuses; nothing was changed.
    "schema_name_invalid": ExitCode.REFUSED,
    "schema_object_not_found": ExitCode.REFUSED,
    "schema_access_denied": ExitCode.REFUSED,
    "schema_fetch_failed": ExitCode.REFUSED,
    "schema_response_invalid": ExitCode.REFUSED,
    # INT-031: offline, metadata never fetched; the person signs in first.
    "schema_not_cached": ExitCode.REFUSED,
    "mapping_version_not_found": ExitCode.REFUSED,
    "validation_not_a_table": ExitCode.REFUSED,
    "validation_nothing_to_keep": ExitCode.REFUSED,
    "validation_run_unknown": ExitCode.REFUSED,
    "record_type_not_found": ExitCode.REFUSED,
    "field_not_dependent": ExitCode.REFUSED,
    "environment_not_bound": ExitCode.REFUSED,
    "xref_out_exists": ExitCode.REFUSED,
    # Quick Load (INT-044)
    "quick_load_needs_workbench": ExitCode.REFUSED,
    "quick_load_strict_privacy": ExitCode.PRIVACY_GATE_BLOCKED,
    "strict_release_target": ExitCode.PRIVACY_GATE_BLOCKED,
    "strict_release_artifact": ExitCode.PRIVACY_GATE_BLOCKED,
    "strict_release_mapping": ExitCode.PRIVACY_GATE_BLOCKED,
    # INT-149, INT-151: a file out of a strict workspace that isn't an approved masked table.
    "strict_export": ExitCode.PRIVACY_GATE_BLOCKED,
    # INT-149: every row of a load-ready export is blocked; nothing was written.
    "load_ready_nothing": ExitCode.VALIDATION_BLOCKED,
    "quick_load_not_ready": ExitCode.VALIDATION_BLOCKED,
    "quick_load_mapping_changed": ExitCode.VALIDATION_BLOCKED,
    "quick_load_unknown_not_accepted": ExitCode.VALIDATION_BLOCKED,
    "quick_load_upsert_key": ExitCode.REFUSED,
    # INT-130: saving a job's results as files; nothing is written when refused.
    "result_export_running": ExitCode.REFUSED,
    "result_export_no_results": ExitCode.REFUSED,
    "result_export_archived": ExitCode.REFUSED,
    "result_export_exists": ExitCode.REFUSED,
    "result_export_folder_missing": ExitCode.REFUSED,
    "result_export_too_large": ExitCode.REFUSED,
    "result_export_empty": ExitCode.REFUSED,
    # INT-131: the failure review reads an ended job; nothing is changed.
    "review_not_ended": ExitCode.REFUSED,
    "review_job_part": ExitCode.REFUSED,
    "review_no_failures": ExitCode.REFUSED,
    # 0.4.0 review: typed errors that had no code and exited 4. Each refused before
    # anything was changed.
    "mapping_version_exists": ExitCode.REFUSED,
    "mapping_version_damaged": ExitCode.REFUSED,
    "user_match_not_set": ExitCode.REFUSED,
    "lookup_access_denied": ExitCode.REFUSED,
    "lookup_query_failed": ExitCode.REFUSED,
    "lookup_response_invalid": ExitCode.REFUSED,
    "lookup_name_invalid": ExitCode.REFUSED,
    "lookup_not_a_table": ExitCode.REFUSED,
    "preflight_not_a_table": ExitCode.REFUSED,
    "result_export_failed": ExitCode.REFUSED,
    "preview_column_missing": ExitCode.REFUSED,
    "rebind_not_needed": ExitCode.REFUSED,
}


def exit_code_for(error: BaseException) -> ExitCode:
    """Return the exit code for ``error``; anything unmapped is internal."""
    code = getattr(error, "code", None)
    if isinstance(code, str):
        return EXIT_FOR_ERROR.get(code, ExitCode.INTERNAL)
    return ExitCode.INTERNAL
