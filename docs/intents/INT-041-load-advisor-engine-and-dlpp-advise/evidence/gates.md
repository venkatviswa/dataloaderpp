# INT-041 gate run

Code in one commit: ad6b9f3. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 13, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 2,406 passed, 2 skipped (45 new). mypy strict, ruff, import contracts (7 kept), core branch coverage and the secret scan green; `core/advisor.py` 97%, `application/advisor/service.py` 100%, `cli/commands/advise.py` 97%. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run. GitHub stopped starting jobs on Dec 13 (spending limit), and Venkat chose to keep building on local checks; INT-041 is listed in docs/delivery/ci-owed.md.

## Done when

- AC-35's 200/500 scenario (connected) gives the order, the external ID link, Collections with request counts, the seeded blockers and the budget line: `test_ac35_small_scenario_connected` (`tests/unit/test_advisor_service.py`), `test_connected_uses_describe_and_limits`, `test_seeded_blockers_from_preflight_and_mapping` (`tests/unit/test_core_advisor.py`).
- The 30,000-record scenario picks Bulk 2.0 and its cost matches AC-29 (24 requests, 3 batches): `test_ac35_large_scenario_picks_bulk`, `test_bulk_scenario_cites_the_threshold_and_bulk_cost`.
- Every line cites a check, rule or estimate ID and its input, and output is deterministic: `test_every_line_has_a_source`, `test_advice_is_deterministic_and_renders`.
- Offline, what needs the org is "not checked", never passed: `test_offline_ac35_small_scenario`, `test_offline_without_declared_external_id_is_not_checked`.
- Read-only: `tests/security/test_advisor_read_only.py` (GET only; no plan, job, writer or connector import).
- CLI: `tests/unit/test_cli_advise.py` (text, Markdown, JSON, `--out` never replaces, exit 1 on a block, bad scenario refused).
- Red run: `red-run.md`.

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] ADV-05's translation status waits on INT-030 (DEC-12); it is listed as not checked.
- [Spec] The service calls the core router and budget functions rather than `RoutingService`; see Departures. The numbers are the same functions either way.
- [Bugs] A declared relationship whose parent is outside the scenario does not affect the order; describe references outside the scenario are skipped.
- [Bugs] A preflight UNKNOWN count is listed under "Not checked" with its code, never as passed.
- [Security] Mapping findings print the target field only, never the source column name; logs carry the mode and counts only. Markdown escapes backticks, brackets, asterisks, underscores and angle brackets.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
