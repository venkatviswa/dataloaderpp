# INT-026 gate run

Code in one commit: d38025b. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 13, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 1,796 passed, 2 skipped (96 new or changed). mypy strict, ruff, import contracts, core branch coverage (99% overall) and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI. Scope check: 16 files changed, 2 outside the list, both recorded under Departures.

GitHub Actions: not run. GitHub stopped starting jobs on Dec 13 (spending limit), and Venkat chose to keep building on local checks; INT-026 is listed in docs/delivery/ci-owed.md. Nothing here is platform-specific.

## Done when

- Suggestions follow API name, label, alias, similarity; fit types; never reuse a target, on the INT-024 Account and Case fixtures: `tests/unit/test_mapping_engine.py`, the `test_*suggest*`, `test_type_fit_on_exact_names` and `test_no_target_twice_and_best_wins` cases.
- Every finding code has a test that triggers it: `test_blocking_findings` (18 cases over the 14 blocking codes), `test_object_mismatch`, `test_unknown_access_and_type`, `test_case_owner_is_required_and_polymorphic`, `test_unmapped_and_excluded_columns`, `test_stale_fingerprints`; order: `test_blocked_beats_unknown_and_warning`, `test_worst_readiness`.
- `mapping.schema.json` published and `dlpp validate --kind mapping` works offline: `test_published_mapping_schema_matches_the_model`, `test_validate_a_good_mapping`, `test_validate_a_bad_mapping_exits_1_without_values`, `test_validate_refuses_a_huge_mapping`.
- Constants never reach errors, findings or logs: `tests/security/test_mapping_keeps_no_values.py`.
- Red run: `red-run.md` (93 failed, 1 passed).

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] Upsert asks for the same required fields as insert, since any row may create a record. A later load setting could relax this for "update only if found" runs; that is LDS territory, not mapping.
- [Spec] `Id` mapped on an upsert keyed by an external ID is treated as an ordinary field, so describe marks it read-only and the check blocks it. That matches how Salesforce ignores `Id` there, and the message points the user at the key.
- [Bugs] Similarity uses Python's `difflib` ratio on normalized names and labels, rounded to four places; ties fall back to column then field order, so the result is the same on every run (`test_suggestions_are_deterministic`).
- [Security] Mapping files can hold record values as constants and client column names, so they stay in the workspace. The engine logs only the operation, readiness and counts.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
