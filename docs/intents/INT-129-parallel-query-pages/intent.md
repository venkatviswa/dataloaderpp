# INT-129: Download Bulk query results in parallel

- **Release:** 0.7.0 (loader completion; placed in 0.6.0 Dec 19, 2026, moved to 0.7.0 Dec 25, 2026 by Venkat)
- **SPEC IDs:** §9.3 (large extracts)
- **ADRs touched:** none
- **Size:** one to two days part-time
- **Status:** planned (added Dec 19, 2026 from the Bulk API 2.0 parity review; Venkat: "Rest we can plan for 0.5 or 0.6")
- **Mockup:** none

## Why

Large extracts finish faster when result pages download side by side. API 58 and later offer `/resultPages`, which hands out several page links at once.

## Scope

- `connectors/salesforce/bulk_query.py`: `result_pages()` (`GET /jobs/query/{id}/resultPages`, up to five `resultUrl` per answer, follow `nextRecordsUrl` until `done`).
- `application/bulk_query/service.py`: download pages with a small worker pool (default 3), streaming each to disk (INT-122), and assemble in page order.
- Fall back to locator paging on API versions under 58.

## Out of scope

- Changing PK chunking (Salesforce decides).

## Constraints

- Builds on INT-122's streaming download.
- Same API version as the job (409 otherwise).
- Worker pool size capped at 5.

## Decisions made before starting

- Default 3 workers; a setting for 1 to 5.

## Open questions

- None.

## Files that change

- src/dataloaderpp/connectors/salesforce/bulk_query.py
- src/dataloaderpp/application/bulk_query/service.py
- tests/unit/test_bulk_query_client.py
- tests/unit/test_bulk_query_service.py

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| test_bulk_query_client.py | result_pages follows nextRecordsUrl until done | no method |
| test_bulk_query_service.py | six fake pages download with three workers and assemble in order | serial only |
| test_bulk_query_service.py | API 57 falls back to locator paging | no fallback |

## Done when

- [ ] Query results download in parallel on API 58+, in order, with locator fallback
- [ ] Full gate green (`bash scripts/check.sh`)
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
