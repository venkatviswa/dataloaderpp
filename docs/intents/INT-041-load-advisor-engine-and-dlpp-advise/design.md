# INT-041 design

## Problem

Turn a short scenario ("upsert 1,200 accounts, insert 30,000 contacts") into advice a person can act on and check: load order, how to link parents, which API each object takes and why, what blocks, what it costs, and what was not checked. The advice must come from the engines that will run the load, cite every line, stay deterministic and never reach anything that writes.

## Options considered

| Option | For | Against |
|---|---|---|
| Build the advice inside the routing service | One place for API choice | The routing service is per load and logs per call; the advisor needs per-object routes and one total |
| Call the core router and budget functions from a pure `advise()` | Pure, testable without fakes; the service only fetches | The service does not reuse `RoutingService` |
| Free-text advice | Short to write | No citations, not testable line by line |

## Chosen approach

`core/advisor.py` holds the scenario contract and a pure `advise(scenario, *, describes, limits, preflight, lookups, policy)` that builds typed `AdviceLine`s by section, each with one or more `AdviceSource(id, input)`. It calls `recommend`, `estimate_cost` and `check_budget` from `core/routing.py` directly, so the advisor and the router can never disagree. `application/advisor/service.py` only fetches: one describe per scenario object and declared parent, one `/limits` read, then `advise()`. With no describe reader the advice is offline and says so line by line.

Load order: Tarjan's strongly connected components, then Kahn's order over the components with a heap on the lower-case name, so ties always fall the same way. A self-lookup or a multi-object component is a "two passes" warning that names the fields.

Parent links: describe external ID fields (unique first, then by name), else declared ones offline; connected with none, a warning that says query and rewrite, or create one, and never to copy source record IDs.

## Interfaces

- `parse_scenario(raw: bytes) -> Scenario` (1 MiB, JSON, repeated and unknown keys refused), `scenario_sha256(scenario) -> str`.
- `load_order(objects, relationships) -> LoadOrder(order, two_pass)`; `relationships_from_describes(scenario, describes)`.
- `advise(...) -> Advice(scenario_sha256, mode, lines)`, `Advice.blocked`; `render_text(advice)`, `render_markdown(advice)`.
- `AdvisorService(describes: DescribeReader | None, limits: LimitsSource | None, *, policy, logger).advise(scenario, *, preflight, lookups)`.
- `dlpp advise SCENARIO.json [--format text|markdown|json] [--out FILE]`: exit 0, 1 when a line blocks, 3 for a bad scenario or an existing `--out` file.
- Error codes `scenario_too_large`, `advice_target_exists` (both refused).

## Risks and how the tests cover them

- Advice that passes what it never checked: offline tests assert "not checked" lines for values, parent keys, external IDs, budget and translations.
- Advice that disagrees with the router: the cost lines are asserted against AC-29's numbers (6 and 24 requests, 3 batches).
- A write path through the advisor: the security test fails on any HTTP method but GET and checks the advisor modules' imports.
- A source column name or value in the advice: the seeded mapping finding names a source column and the test asserts it never appears; the log test asserts no object or field names.
