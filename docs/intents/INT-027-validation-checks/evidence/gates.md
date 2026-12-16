# INT-027 gate run

Code in one commit: 046e2aa. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 13, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 1,875 passed, 2 skipped (79 new). mypy strict, ruff, import contracts, core branch coverage (99% overall, `core/preflight.py` 100%) and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI. Scope check: 5 files changed, none outside the list.

GitHub Actions: not run. GitHub stopped starting jobs on Dec 13 (spending limit), and Venkat chose to keep building on local checks; INT-027 is listed in docs/delivery/ci-owed.md. Nothing here is platform-specific.

## Done when

- Every check code has a triggering test and a clean neighbour row that passes: `tests/unit/test_preflight_engine.py`, from `test_required_blank_on_insert_only` to `test_record_type_ids_must_be_available`, plus the dependent picklist cases; codes and readiness in `tests/unit/test_core_preflight.py`.
- Diagnostics and ready files written, ready rows keep lineage and payload marks: `test_clean_insert_passes`, `test_ready_rows_keep_lineage_columns_and_marks`, `test_constants_are_checked_for_every_row`.
- No value leaves through the report, diagnostics, errors or logs: `tests/security/test_preflight_keeps_no_values.py`.
- Red run: `red-run.md` (77 failed, 2 passed).

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] A dependent value is checked only when its controller is mapped and not blank in the same row; a dependent mapped without its controller is left to Salesforce. Recorded as a decision in the intent.
- [Spec] Upsert asks for required fields like insert, since any row may create a record (same rule as INT-026).
- [Bugs] Number digits are counted after dropping leading zeros, so `007` is one digit; trailing zeros after the point do not count as decimals. Both have tests in `test_numbers`.
- [Bugs] A zoned date-time column is converted to UTC before testing, matching how the export writes it; a naive one is flagged `datetime_without_zone` until INT-034 adds the source time zone setting.
- [Security] Picklist values are tested in Python once per distinct value; neither the values nor the combinations are logged or written. The log line holds the operation, readiness and counts only.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
