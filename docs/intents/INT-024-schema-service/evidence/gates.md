# INT-024 gate run

Code in one commit: 1a2fa4c. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 13, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 1,698 passed, 2 skipped (152 new). mypy strict, ruff, import contracts and core branch coverage green; `core/schema.py` at 98% before two small tests for the version's repr and hash and an unknown checkbox text were added. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run. GitHub stopped starting jobs on Dec 13 (spending limit), and Venkat chose to keep building on local checks; INT-024 is listed in docs/delivery/ci-owed.md. The Windows run owes the cache's permission and replace behaviour on NTFS (owner-only is POSIX-tested here).

## Done when

- Describe and UI API parse into frozen models, unknown kept as unknown: `tests/unit/test_schema_parse.py`, `test_missing_access_flag_stays_unknown`.
- Dependent picklists for picklist and checkbox controllers and per record type: `test_dependent_values_from_describe`, `test_checkbox_controller_uses_false_then_true`, `test_dependent_values_for_a_record_type`.
- Cache-first service keyed by environment, org and API version: `tests/unit/test_schema_service.py`, `test_keys_are_kept_apart`.
- On-disk cache where Venkat chose (cache folder in the data folder), owner-only, no client name in a path: `tests/unit/test_schema_cache.py`, `test_cache_paths_hold_no_names`.
- SUPPORT_MATRIX: minimum API version 60.0 and the schema cache row.
- Errors and logs hold no names or values: `tests/security/test_schema_errors_have_no_values.py`, `test_logs_carry_counts_not_names`.

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] Record type checks compare the first 15 characters of the ID, so a 15-character ID from a CSV matches the 18-character one describe returns. The UI API call uses the ID as given.
- [Spec] A controlling value that is not in the controller's list gives no allowed values rather than an error, so validation (INT-027) reports it once as a bad controlling value instead of the lookup failing.
- [Bugs] The cache does not expire entries by age; the service refetches on `refresh=True`, and INT-025's object explorer will offer that as Refresh. A per-entry age can be added there if needed.
- [Security] Cache files hold describe output, which includes picklist values; that is why they live in the owner-only data folder, are named by hash and are left out of support bundles (STO-10 lists the stores a bundle may hold, and the cache is not one).

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
