# INT-119: Split one plan across several Bulk jobs

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** §9.3, LDS-05, §11.3
- **ADRs touched:** none
- **Size:** two to three days part-time
- **Status:** done (Dec 19, 2026; local commit, CI owed)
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

- None left.

## Decisions made while building

- The plan's job stays the one job a person sees. When the plan's table needs more than one Bulk job, the plan's job becomes the parent and the send opens one child job per part (`JobService.open_parts`) before anything goes to Salesforce. Each part has its own journal (states, Salesforce job, result files) and the plan's job, hash and approval; parts start Approved and are never sent on their own (`SendRefusal.PART`).
- The split is the one prepare already made: `bulk_parts` cuts on row boundaries by the plan's `bulk_records_per_job` and `bulk_bytes_per_job`, both in the plan hash, so changing either needs a new approval. The defaults (1,000,000 records, 100,000,000 bytes) keep every part within Salesforce's 100 MB upload.
- The plan's job binds every part's upload when it starts, and each part binds its own when it starts, so the payload check covers the whole load and each Bulk job.
- Parts run one after another. A cancel asked on the plan's job stops the running part at its next check (the part's cancel check reads its parent) and starts no more parts. A part that ends Unknown, or that Salesforce refused before it ran, also stops the rest. Parts never started stay Approved; the plan's job keeps their rows as its own unprocessed file and ends with the summed counts.
- Results join on the plan's job: `reconcile_bulk_parts` matches each part's files to that part's rows of the joined upload. A key repeated only across parts is not ambiguous, because each part's files only speak for that part.
- A part that outlasts the wait leaves the plan's job Running, as one Bulk job does today; nothing resumes on its own (the backlog item "reopen and keep watching a Bulk job" covers that).
- `dlpp plan show` lists the plan's jobs and parts. The plan's split settings already show there as `Setting bulk_records_per_job` and `Setting bulk_bytes_per_job`; the plain-words settings summary says a bigger load goes as parts.
- The Load step shows the run's result line, which now ends with which parts ran ("In 2 Bulk jobs: part 1 Succeeded, part 2 not started."); no screen layout changed apart from the Jobs page's Parts of this load card, so no mockup board was drawn.

## Files that change

- src/dataloaderpp/core/bulk_ingest.py
- src/dataloaderpp/core/journal.py
- src/dataloaderpp/core/reconcile.py
- src/dataloaderpp/core/load_settings.py
- src/dataloaderpp/infrastructure/workspace/state_migrations.py
- src/dataloaderpp/infrastructure/workspace/store.py
- src/dataloaderpp/application/jobs/__init__.py
- src/dataloaderpp/application/jobs/service.py
- src/dataloaderpp/application/jobs/send.py
- src/dataloaderpp/application/jobs/bulk_ingest.py
- src/dataloaderpp/application/jobs/reconcile.py
- src/dataloaderpp/cli/commands/jobs.py
- src/dataloaderpp/cli/commands/plans.py
- src/dataloaderpp/ui/jobs_page.py
- src/dataloaderpp/ui/jobs_view.py
- src/dataloaderpp/ui/help/*.md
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
| tests/unit/test_cli_bulk_parts.py | `dlpp job list`, `job show` and `plan show` name the parts | (added while building) |
| tests/unit/test_ui_jobs_parts.py, tests/gui/test_jobs_parts.py | The Jobs list counts parts and the detail lists each one | (added while building) |

## Done when

- [x] The tests above pass
- [x] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md` (dependency audit owed to CI)
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
