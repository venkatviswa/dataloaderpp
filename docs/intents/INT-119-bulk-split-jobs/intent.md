# INT-119: Split one plan across several Bulk jobs

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** §9.3, LDS-05, §11.3
- **ADRs touched:** none
- **Size:** two to three days part-time
- **Status:** planned (after INT-118)
- **Mockup:** none expected (Load and Jobs show the job count and each job's progress in the current look)

## Why

Venkat, Dec 18: "Add 3 to 6 as intents", from a list of gaps left after INT-116 and INT-117. INT-038 sends one Bulk 2.0 ingest job per plan and refuses an upload over 100 MB (`MAX_UPLOAD_BYTES` in `core/bulk_ingest.py`), so a large but ordinary load is refused instead of split.

## Scope

- Plan: a Bulk plan splits its rows into parts by bytes and records within the documented limits (each upload under 100 MB, conservative defaults), on row boundaries, with the split fixed in the plan hash.
- Run: one Bulk job per part, run in order, each journaled with its part number; the approval covers all parts. Cancel stops starting new parts and says which parts already ran.
- Results: success, failure and unprocessed rows of every part join back into one reconciliation, matched to the source rows, so errors and retry work across parts.
- Load, Jobs and `dlpp plan show` / `dlpp job show` name the number of parts and each part's state.

## Out of scope

- Running parts in parallel (later; parts run one after another to stay inside daily limits and lock order).
- Bulk API 1.0.

## Constraints

- No new library. Tests that must not change: `tests/security/`. Contract tests only (no live Salesforce calls in CI).

## Open questions

- None yet.

## Files that change

- src/dataloaderpp/core/bulk_ingest.py
- src/dataloaderpp/core/load_settings.py
- src/dataloaderpp/connectors/salesforce/bulk_ingest.py
- src/dataloaderpp/application/plans/service.py
- src/dataloaderpp/application/jobs/bulk_ingest.py
- src/dataloaderpp/application/jobs/reconcile.py
- src/dataloaderpp/ui/plan_load_panel.py
- src/dataloaderpp/ui/jobs_page.py
- src/dataloaderpp/ui/jobs_view.py
- BUILD_PLAN.md
- BUILD_STATUS.md
- CHANGELOG.md
- tests/unit/*.py
- tests/gui/*.py
- docs/**

## Tests first (proposed)

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_bulk_split.py | A plan over 100 MB splits into parts, each under the limit, on row boundaries | refused as too large |
| tests/unit/test_bulk_split.py | The split is part of the plan hash; changing it cancels the approval | not in the hash |
| tests/unit/test_bulk_split_run.py | Each part runs as its own journaled job, in order | one job only |
| tests/unit/test_bulk_split.py | Results of all parts join into one reconciliation matched to source rows | one job's results only |
| tests/unit/test_bulk_split_run.py | Cancel after part 1 starts no more parts and names what ran | (guard) |

## Done when

- [ ] The tests above pass
- [ ] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
