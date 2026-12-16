# INT-044 part 1 gate run

Code in one commit: fba5c45. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 15, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 4,841 passed, 2 skipped, 5 deselected (36 new). mypy strict (208 source files), ruff, import contracts (7 kept), core branch coverage, the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check: 11 files changed, 0 out of scope. Secret scan from ccc0a47: 0 findings.

GitHub Actions: not run (stopped since Dec 13). INT-044 is not closed (part 2 is open), so it goes on docs/delivery/ci-owed.md when it closes.

No new library (openpyxl, already approved, writes the XLSX test file). No Salesforce call: routing and the Load Advisor run offline.

## Done when (part 1)

- Step 1: `tests/unit/test_quick_load_service.py::test_delete_goes_to_the_workbench`, `::test_an_upsert_needs_an_external_id_field_of_the_object`, `::test_a_key_is_only_for_upsert`, `::test_every_step_shows_the_path_the_type_and_the_verified_org`; `tests/security/test_quick_load_gates.py::test_production_is_refused_at_the_first_step`, `::test_another_clients_environment_is_refused`, `::test_strict_privacy_refuses_before_any_file_is_read`.
- Step 2: `::test_only_csv_and_xlsx_are_imported`, `::test_an_xlsx_file_imports_its_first_sheet`; `tests/unit/test_core_quick_load.py::test_other_files_go_to_the_workbench`.
- Step 3: `::test_the_suggested_mapping_maps_each_field_once_and_leaves_the_rest_out`.
- Step 4: `::test_five_steps_end_in_an_approved_job_on_the_frozen_api`, `::test_blocked_rows_block_the_plan`.
- Step 5: `::test_five_steps_end_in_an_approved_job_on_the_frozen_api`, `::test_the_plan_binds_the_route_and_the_load_settings`; `tests/security/test_quick_load_gates.py::test_nothing_starts_without_an_approval`, `::test_a_wrong_phrase_does_not_approve`, `::test_a_rebind_after_approval_voids_the_plan`.
- Strict privacy: `tests/security/test_quick_load_gates.py::test_strict_privacy_turned_on_later_refuses_every_write_step`.
- Red run: `red-run.md`.

Part 2 (the page in the Dec 15 look) is open.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
