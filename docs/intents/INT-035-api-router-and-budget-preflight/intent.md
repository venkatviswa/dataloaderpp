# INT-035: API router and budget preflight

- **Release:** 0.4.0 (MVP loader)
- **SPEC IDs:** §9.3 (Collections for small loads, Bulk 2.0 for large ones, roughly over 2,000 records), ADV-04 (the API choice, the threshold that decided it and the trade-off in one line), BUD-01 (read `/limits` before approval), BUD-02 (estimate calls and Bulk batches per adapter), BUD-03 (documented ceilings), BUD-04 (warn below 20% remaining after the plan, block below 5%), BUD-05 (re-read at submit; a drop below the block line stops the run), DEC-10 and DEC-13 (defaults accepted in the build order), AC-29
- **ADRs touched:** none
- **Size:** one or two days part-time, one commit for the code, one for the docs
- **Status:** done
- **Mockup:** none

## Why

Before approving a load, the user should see which Salesforce API it will use and why, and whether the org has enough daily allocation left for it, given that other integrations share that allocation. If the allocation drops below the safe line between approval and submit, the run should stop and ask again instead of starving everything else in the org.

## Scope

- `src/dataloaderpp/core/routing.py` (new):
  - `recommend(records, object_name, settings, *, threshold=2000, preferred=None)`: Collections up to the threshold, Bulk 2.0 above it, or the adapter the user chose. The `Route` says which, the record count, the threshold, the reason and the trade-off in one line, and carries INT-034's `adapter_gaps` for that adapter. `route_settings(route)` puts the adapter and threshold into the plan as `route.` pairs, so the plan hash binds the choice.
  - `OrgLimits` (the four `/limits` allocations BUD-01 names, each maximum and remaining, and when they were read) and the `LimitsSource` port.
  - `estimate_cost(route, settings, *, extra_requests=0, bulk_jobs=None)`: Collections requests are records divided by the batch size, rounded up; each Bulk 2.0 job costs create, upload, close, 10 status checks and 3 result downloads, and one Bulk batch per 10,000 of its records. Extra requests cover describe and lookup calls the caller already knows about. `bulk_jobs` takes the record count of each job when the serializer has split them by bytes.
  - `BudgetPolicy` (warn below 20%, block below 5% of the maximum left after the plan; per client later) and `check_budget(estimate, limits, policy)`: one line per allocation with needed, remaining, maximum, left after the plan and a state (within, warning, blocked, not checked). It also checks Bulk 2.0's 150,000,000 records a day and 15,000 batches a day against the plan alone. With no limits (offline), every line is "not checked".
  - `recheck_budget(...)`: the submit-time check; raises `budget_dropped` when the fresh limits now block.
  - Errors: `budget_blocked`, `budget_dropped`, `limits_unavailable`, `limits_response_invalid`, `limits_access_denied`, `limits_fetch_failed`.
- `src/dataloaderpp/connectors/salesforce/limits.py` (new): `parse_limits` and `LimitsClient`, a `LimitsSource` over the existing GET-only transport (`/services/data/vNN.0/limits/`). Unknown entries are ignored; a missing one is "not checked"; failures map to typed errors that never quote the response.
- `src/dataloaderpp/application/routing/` (new): `RoutingService.assess(...)` returns the route, the estimate and the budget report, reading limits when a source is connected; `require_within_budget(assessment)` refuses a blocked plan; `recheck(assessment)` re-reads limits at submit. Logs carry the adapter, counts and states only.
- `src/dataloaderpp/cli/exit_codes.py`: the new error codes (`budget_blocked` and `budget_dropped` exit 13, as CLI-07 already set aside).

## Out of scope

- Composite, Composite Graph, Bulk API 1.0 serial mode and REST rows as router choices: V1 (0.7.0 since the Dec 25 release order).
- Query job and result-storage estimates for exports and lookups: the limits are read and shown, but this intent estimates writes only; read-side estimates come with the 0.3.0 query work when it is wired to plans.
- Recording estimated against actual use in the job journal (BUD-06): 0.7.0 (0.6.0 before the Dec 25 release order).
- Showing the route and budget in `dlpp plan` and the plan screen: INT-045 and the 0.4.0 UI intents. Per-client policy editing: with the client screens.
- A live `/limits` call: tests use a fake transport and a synthetic `/limits` file.

## Constraints

- Core imports stdlib and Pydantic only; application imports core only, with limits coming in through the `LimitsSource` port; connectors import core only.
- The estimate is a planning aid, not a guarantee (BUD-04): the summary says so.
- No record values anywhere: the router and budget see counts only.
- No new library.
- Tests that must not change: all existing tests.

## Decisions made before starting

- DEC-10: the threshold starts at Salesforce's guideline of 2,000 records; exactly 2,000 goes to Collections. The user can choose either adapter; the route then says the user chose it, and the gaps still show.
- DEC-13: warn when less than 20% of an allocation's maximum would be left after the plan, block below 5% or when the plan needs more than remains.
- Status checks per Bulk job are estimated at 10 until BUD-06 calibrates them against real runs.
- `DailyBulkApiBatches` covers both Bulk APIs, so the 15,000-a-day ceiling is checked against `/limits` when present and against the plan alone when not.
- A limits read older than 5 minutes is not trusted at submit (values can lag by up to 5 minutes [S25]); the recheck always reads afresh.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/routing.py
- src/dataloaderpp/connectors/salesforce/limits.py
- src/dataloaderpp/application/routing/__init__.py
- src/dataloaderpp/application/routing/service.py
- src/dataloaderpp/cli/exit_codes.py
- tests/unit/test_core_routing.py
- tests/unit/test_limits_client.py
- tests/unit/test_routing_service.py
- tests/fixtures/limits/*

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_core_routing.py | threshold, user choice, gaps, route pairs, estimate formulas, budget states and ceilings, recheck | module missing |
| tests/unit/test_limits_client.py | parse the synthetic `/limits`, missing and malformed entries, HTTP failures | module missing |
| tests/unit/test_routing_service.py | offline, connected within, warning and blocked, refusing a blocked plan, a drop between approval and submit, the log | module missing |

## Done when

- [x] Collections and Bulk 2.0 estimates for fixed record counts match the documented formulas (AC-29)
- [x] A plan below the block line is refused, and a drop in allocation between approval and submit stops the run (AC-29)
- [x] The route names the adapter, the threshold and the reason, and the plan hash binds the adapter
- [x] Full gate green (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
