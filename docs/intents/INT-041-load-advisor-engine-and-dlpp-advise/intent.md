# INT-041: Load Advisor engine and `dlpp advise`

- **Release:** 0.4.0 (MVP loader)
- **SPEC IDs:** §11.8, ADV-01 to ADV-09 and ADV-11 (ADV-10 is V2), AC-35, CLI-04 (`advise`, offline mode needs no connection)
- **ADRs touched:** none (ADR-014 already chose a rule-based advisor for the MVP)
- **Size:** two days part-time, one commit for the code, one for the docs
- **Status:** done
- **Mockup:** none

## Why

People often start with a question ("200 accounts and 500 contacts: what should I do?") rather than a mapping. The advisor answers it from the engines that will run the load: the router and budget (INT-035), preflight (INT-027), lookups (INT-028), describe (INT-024) and load settings (INT-034). It adds no Salesforce rules of its own; it orders, explains and cites. It never writes, plans, approves or runs anything.

## Scope

- `src/dataloaderpp/core/advisor.py` (new):
  - `Scenario` (a versioned JSON file, 1 MiB cap, unknown keys refused): objects with operation and record count, each count marked typed or measured; declared relationships (child object, lookup field, parent object) and declared parent external ID fields, for offline mode; optional load settings; optional router threshold.
  - `load_order(...)`: parents before children from describe relationships or the declared list; self-lookups and cycles reported as needing two passes, never silently ordered; ties ordered by name so the answer is deterministic.
  - Parent linking: names the parent's external ID field (unique ones first) or says none exists and what that means (query the target, then rewrite; or create one). Never recommends copying source record IDs.
  - `AdviceLine` (section, plain text, and one or more sources: the check, rule or estimate ID and the input that produced it) and `Advice` (scenario hash, mode, ordered lines, the "not checked" lines). A line with no source cannot be built.
  - Blocking checks from preflight and lookup reports when given: each check code with its count, field and how to clear it; duplicate-rule control on Bulk 2.0 from the router's gaps (LDS-02).
  - API cost per object and in total, from `estimate_cost` and `check_budget`; the planning-aid sentence.
  - Offline mode: every check that needs the org (describe relationships, budget, lookups, translations) is listed as "not checked (offline)", never as passed.
  - Exports: plain text, redacted Markdown and JSON with check IDs (ADV-11). Inputs are counts, names and check codes, so no record value can reach them.
- `src/dataloaderpp/application/advisor/` (new): `AdvisorService.advise(scenario, *, preflight=..., lookups=...)` composes the routing service, a describe reader when connected, and the reports given; logs carry counts and states only.
- `src/dataloaderpp/cli/commands/advise.py` (new) and `cli/main.py`: `dlpp advise SCENARIO.json [--format text|markdown|json] [--out FILE]`, offline in this intent (connected wiring comes with INT-023); exit 0, or 1 when the advice lists a blocker.
- `src/dataloaderpp/cli/exit_codes.py`: the new error codes.

## Out of scope

- The LLM follow-up layer (ADV-10): V2.
- The advisor screen: INT-043, with its own mockup.
- Connected `dlpp advise` (sign-in and transports): INT-023 wires the describe reader and limits client into the CLI. The service already takes both ports.
- "Create draft plan from this advice" (ADV-09): with the plan screen, INT-043 and INT-045.
- Translation status (owners, queues, record types): listed as not checked until translation tables exist (INT-030, waiting on DEC-12).
- A published `scenario.schema.json` and `dlpp validate --kind scenario`: later, with the scenario editor.

## Constraints

- Core imports stdlib, Pydantic and other core modules only; application imports core only; the CLI imports application and core.
- Read-only: no advisor module imports the plan service, a write adapter or anything that posts; a security test proves it with a fake transport that fails on any method but GET (AC-35).
- No record values anywhere; deterministic output for the same scenario, describe and versions (ADV-07).
- No new library. Synthetic data only. No live Salesforce call.
- Tests that must not change: all existing tests.

## Decisions made before starting

- Counts typed in the scenario are labelled "typed"; counts from an imported file are "measured" (ADV-01).
- A unique external ID field is preferred over a non-unique one; with several, the first by name.
- `dlpp advise` exits 1 (findings) when any line blocks, like `dlpp validate`.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/advisor.py
- src/dataloaderpp/application/advisor/__init__.py
- src/dataloaderpp/application/advisor/service.py
- src/dataloaderpp/cli/commands/advise.py
- src/dataloaderpp/cli/main.py
- src/dataloaderpp/cli/exit_codes.py
- tests/unit/test_core_advisor.py
- tests/unit/test_advisor_service.py
- tests/unit/test_cli_advise.py
- tests/security/test_advisor_read_only.py
- tests/fixtures/advisor/*

## Departures

- `src/dataloaderpp/application/advisor/service.py`: calls `recommend`, `estimate_cost` and `check_budget` from `core/routing.py` through the pure `core.advisor.advise()` instead of composing `RoutingService`, because the advisor needs a route per object and one total; the numbers come from the same functions.
- `src/dataloaderpp/core/advisor.py`: the scenario's lists are tuples, like the other frozen contracts.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_core_advisor.py | scenario contract, load order, two passes, parent linking, sources on every line, offline not checked, renders | module missing |
| tests/unit/test_advisor_service.py | AC-35's 200/500 and 30,000 scenarios, seeded blockers, cost matching AC-29, connected describe, log | module missing |
| tests/unit/test_cli_advise.py | text, Markdown and JSON output, `--out`, exit codes, bad scenario | command missing |
| tests/security/test_advisor_read_only.py | only GET reaches the fake transport; no advisor module imports the plan service or a writer | module missing |

## Done when

- [x] For the synthetic 200-account / 500-contact and 30,000-contact scenarios, the advice orders parents first, names the external ID link, picks Collections and Bulk 2.0 with the threshold cited, lists seeded blockers and an API cost matching AC-29's formulas (AC-35)
- [x] Every line cites a check ID; offline mode marks org checks "not checked" (AC-35, ADV-07, ADV-08)
- [x] No advisor path creates, approves or runs a plan or makes a write call (AC-35, ADV-09)
- [x] Full gate green (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
