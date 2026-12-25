# INT-035 gate run

Code in one commit: 652235f. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 13, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 2,361 passed, 2 skipped (74 new). mypy strict, ruff, import contracts (7 kept), core branch coverage and the secret scan green; `core/routing.py` 100%, `connectors/salesforce/limits.py` 100%, `application/routing/service.py` 98% (the default clock). The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run. GitHub stopped starting jobs on Dec 13 (spending limit), and Venkat chose to keep building on local checks; INT-035 is listed in docs/delivery/ci-owed.md.

## Done when

- Collections and Bulk 2.0 estimates for fixed record counts match the formulas (AC-29): `test_collections_estimate`, `test_bulk_estimate`, `test_bulk_job_costs_sixteen_requests`, `test_bulk_estimate_takes_job_sizes_from_the_serializer` (`tests/unit/test_core_routing.py`).
- A plan below the block line is refused, and a drop between approval and submit stops the run (AC-29): `test_blocked_plan_is_refused`, `test_drop_between_approval_and_submit_stops_the_run` (`tests/unit/test_routing_service.py`), `test_recheck_passes_and_stops_on_a_drop`, `test_budget_states`.
- The route names the adapter, the threshold and the reason, and the plan hash binds the adapter: `test_router_picks_collections_up_to_the_threshold`, `test_user_choice_wins_and_says_so`, `test_route_settings_bind_the_adapter_into_the_plan_hash`.
- Red run: `red-run.md`.

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] BUD-02 also names query jobs and result storage. They are read and kept in the report's limits for display; estimating them waits for the 0.3.0 read paths to be wired to plans (out of scope in the intent).
- [Spec] 10 status checks per Bulk job is an assumption until BUD-06 (0.7.0 since the Dec 25 release order) compares estimates with real runs; it is a named constant.
- [Bugs] With a maximum of 0 and nothing needed the line is within; a Collections load of 0 records needs 0 requests. Neither sends anything.
- [Bugs] The overall state ranks blocked, then warning, then not checked, then within, so one unread allocation never hides a warning.
- [Security] Errors and log lines carry allocation names, the adapter, counts and states only; the limits client never quotes a response body. The object name is used only to work out Bulk gaps.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
