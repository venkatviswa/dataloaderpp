# INT-035 design

## Problem

A load needs one API choice and one budget answer before approval, and a second budget answer at submit. Other integrations share the org's daily allocations, so the app must not take what is left, and must stop if the allocation dropped after the user approved.

## Options considered

| Option | For | Against |
|---|---|---|
| Router inside the plan service | One call | Plans would import the limits port; harder to show the route on its own in the plan screen |
| Pure core functions plus a thin application service (chosen) | Formulas and states are testable with plain numbers; the service only reads limits and logs | Two places to look |
| Percentages as floats | Shorter | `0.2 * max` rounding at the boundary; whole-number percentages compare exactly |

## Chosen approach

- `core/routing.py` holds the threshold rule, the route text, the estimate formulas, the policy and the budget lines. Everything takes counts; nothing takes a table or a value.
- The estimate per adapter: Collections, records divided by the batch size, rounded up. Bulk 2.0, 16 requests per job (create, upload, close, 10 status checks, 3 result reads) and one batch per 10,000 records of each job. Job sizes come from `bulk_records_per_job`, or from the serializer when it split jobs by bytes.
- A budget line is blocked when the plan needs more than remains, or when what is left after the plan is below 5% of the maximum (`left * 100 < 5 * maximum`), and a warning below 20%. Exactly 20% and exactly 5% are on the safer side of each line. A maximum of 0 blocks any need.
- Collections plans show only `DailyApiRequests`. Bulk 2.0 plans add `DailyBulkApiBatches`, Bulk 2.0's 150,000,000 records a day against the plan alone, and its 15,000 batches a day when the org did not report the allocation.
- The route goes into the plan as `route.adapter`, `route.chosen_by` and `route.threshold`, so a different adapter is a different plan hash.
- `recheck_budget` refuses a limits read older than 5 minutes; the service always reads afresh, so this only guards a caller that reuses an old read.

## Interfaces

- `recommend(records, object_name, settings, *, threshold=2000, preferred=None) -> Route`
- `route_settings(route) -> tuple[tuple[str, str], ...]`
- `estimate_cost(route, settings, *, extra_requests=0, bulk_jobs=None) -> CostEstimate`
- `check_budget(estimate, limits | None, policy=None) -> BudgetReport` (`state`, `blocked_names()`, `summary_lines()`)
- `recheck_budget(estimate, limits, policy=None, *, now, max_age=5 min) -> BudgetReport`
- `OrgLimits`, `LimitValue`, `Allocation`, `LimitsSource` (`read_limits()`)
- `connectors/salesforce/limits.py`: `parse_limits(body, read_at)`, `LimitsClient(http, api_version, *, clock)`
- `application/routing`: `RoutingService(limits, *, policy, threshold, clock, logger)` with `assess`, `require_within_budget`, `recheck`; `Assessment(route, estimate, budget)`

## Risks and how the tests cover them

- Off-by-one at the lines: parametrized boundaries at exactly 20% and 5% (`test_budget_states`).
- A failed limits read taken as "fine": the read error propagates (`test_a_failed_read_is_not_taken_as_within`).
- Leaking an object name or an error body: the log test checks the object name is absent; the client tests plant a session-like string in error bodies.
- A plan approved for Collections and sent by Bulk: `test_route_settings_bind_the_adapter_into_the_plan_hash`.
