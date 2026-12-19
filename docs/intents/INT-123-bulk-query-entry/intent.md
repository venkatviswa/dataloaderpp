# INT-123: Run a Bulk query from the Query tool and the CLI

- **Release:** 0.4.0 (MVP loader)
- **SPEC IDs:** §9.3 (Bulk API 2.0 query for large extracts), §9.2 (query and queryAll), EXP-01 (results become a workspace table), BUD-03
- **ADRs touched:** none expected
- **Size:** two days part-time; split into a (Query tool) and b (CLI) if it grows
- **Status:** planned (added Dec 19, 2026 from the Bulk API 2.0 parity review; Venkat: "Add all three")
- **Mockup:** needs a board for the Query tool's "Run as Bulk job" state

## Why

When a query is too big for the Query tool, the app already says "run larger reads as a Bulk query job", but there is no way to start one. People need a button and a command that do it.

## Scope

- `ui/query_view.py`, `ui/query_page.py`, `ui/query_widgets.py`: a "Run as Bulk job" action beside Run, shown when the row cap is hit and always in a menu. It shows state, records so far, Cancel (aborts the job), and ends with "Open as dataset", as the REST result does.
- `core/soql.py`: a Bulk gate that refuses SOQL Bulk query can't run (GROUP BY, OFFSET, TYPEOF, aggregate functions including COUNT(), FIELDS(), parent-to-child subqueries, compound address and geolocation fields) with a plain reason.
- `core/bulk_query.py`: a hint when LIMIT or ORDER BY will turn off PK chunking on a large object; read `isPkChunkingSupported` from the job and show it in the job details.
- New `cli/commands/query.py` and `cli/main.py`: `dlpp query "<SOQL>" --workspace W --client C [--all] [--bulk] [--out FILE]`, saving the result as a workspace table or a CSV.
- `application/bulk_query/service.py`: called from both entry points (already built in INT-039).
- The row cap message in `core/soql.py` and `ui/query_view.py` points at the new action by name.
- Moved here from INT-122 (Dec 19, 2026): query result pages past 64 MB. INT-122 streams ingest result files only, because `tests/security/test_bulk_query_read_only.py` allows the query connector to call only `get`, `post` and `patch`, and that test must not be weakened. Wire the query client with a transport whose reply cap fits a page (up to 1 GB), or ask Venkat to change that test, and prove a 300 MB synthetic page.

## Out of scope

- Parallel result pages (INT-129, 0.6.0).
- Saved SOQL (separate undrawn detail).

## Constraints

- Read only: Bulk query never writes. queryAll keeps its explicit deleted-record wording (§9.2).
- Query job counts toward DailyBulkV2QueryJobs: show the budget line before starting (BUD-03).
- No new libraries.
- Tests that must not change: `test_bulk_query_client.py`, `test_bulk_query_service.py` existing cases.

## Decisions made before starting

- "Run as Bulk job" is offered on the row cap message and from a menu; it is never automatic.
- The SOQL gate runs before the job is created, so a refused query costs no job.
- CLI exit codes follow the existing `exit_codes` mapping for Bulk query errors.

## Open questions

- [ ] Does the Query tool need a mockup board first, as INT-116 had? Planned as yes: the board stops for Venkat's look before the UI part.

## Files that change

- src/dataloaderpp/ui/query_view.py
- src/dataloaderpp/ui/query_page.py
- src/dataloaderpp/ui/query_widgets.py
- src/dataloaderpp/core/soql.py
- src/dataloaderpp/core/bulk_query.py
- src/dataloaderpp/application/bulk_query/service.py
- src/dataloaderpp/cli/commands/query.py
- src/dataloaderpp/cli/main.py
- tests/unit/test_core_soql.py
- tests/unit/test_core_bulk_query.py
- tests/unit/test_ui_query_view.py
- tests/unit/test_cli_query.py

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| test_core_soql.py | GROUP BY, OFFSET, TYPEOF, COUNT(), FIELDS(), a subquery each refused for Bulk with a reason | no Bulk gate |
| test_core_bulk_query.py | ORDER BY on a large object gives the PK chunking hint | no hint |
| test_ui_query_view.py | row cap reached shows "Run as Bulk job"; pressing it starts the service; Cancel aborts | no action |
| test_cli_query.py | `dlpp query --bulk` saves a workspace table from a fake two-page job | no command |

## Done when

- [ ] A Bulk query can be started, watched, cancelled and opened as a dataset from the Query tool
- [ ] `dlpp query --bulk` saves the result as a workspace table or CSV
- [ ] Every unsupported SOQL form in the guide's list is refused before a job is created
- [ ] Full gate green (`bash scripts/check.sh`)
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
