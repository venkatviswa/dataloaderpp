# INT-120: Errors and retry for Bulk jobs from the CLI

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** §11.3, §11.4, AC-12
- **ADRs touched:** none
- **Size:** one to two days part-time
- **Status:** done (Dec 19, 2026; local commit, CI owed)
- **Mockup:** none (CLI only)

## Why

Venkat, Dec 18: "Add 3 to 6 as intents", from a list of gaps left after INT-116 and INT-117. `dlpp job errors` and `dlpp job retry` refuse a Bulk job (`BULK_MESSAGE` in `cli/commands/jobs.py`): matching its result rows back to the source needed the upload rebuilt from the connected schema, which was waiting on connecting (INT-023). Connecting has landed, so the refusal can go.

## Scope

- `dlpp job errors <job>` groups a Bulk job's failed rows by error category and field, as it does for REST jobs, from the job's stored results matched to the plan's rows.
- `dlpp job retry <job>` builds the retry table from a Bulk job's failed (and, if asked, unprocessed) rows as a new table that needs a new plan and approval; nothing is sent.
- Works for a split plan's parts (INT-119): errors and retry cover every part of the plan.
- The window's Review errors and Create retry table use the same service, so the two agree.

## Out of scope

- Fetching results again from Salesforce for a job whose stored results were removed: the command says so and changes nothing.

## Constraints

- No new library. Tests that must not change: `tests/security/`. No live Salesforce calls in CI.

## Open questions

- None left.

## Decisions made while building

- The window already did this (INT-071): `BulkUploads` rebuilt a Bulk job's target and upload from its plan with the schema saved on this computer, and `ReconcileService` matched the stored results. `BulkUploads` and its message moved from `ui/app.py` to `bootstrap.py`, and the CLI uses the same class, so the CLI and the Jobs page can't disagree. No change to `core/reconcile.py` or the services was needed.
- Retry covers the rows certainly not in Salesforce: failed (or only the `--code` ones), rolled back and unprocessed, as the Jobs page's Create retry table does. Unprocessed rows were never sent, so they are always in; no separate flag was added.
- A load sent as parts is reconciled from the plan's job, across every part. Asking for errors or retry on a part is refused with the plan's job to use instead, because a part's rows are only some of the plan's table.
- A Bulk job that keeps no result files on this computer (none stored, or a stored file is gone) is refused before anything is read, with "nothing was changed". Results are not fetched again from Salesforce.
- With no schema saved for the plan's target, the command gives the Jobs page's message (connect to the environment once); the old "comes with connecting" refusal and its `connection_needed` code are gone.

## Files that change

- src/dataloaderpp/cli/commands/jobs.py
- src/dataloaderpp/bootstrap.py
- src/dataloaderpp/ui/app.py
- src/dataloaderpp/ui/help/*.md
- README.md
- BUILD_PLAN.md
- BUILD_STATUS.md
- CHANGELOG.md
- tests/unit/*.py
- tests/gui/*.py
- docs/**

## Tests first (proposed)

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_cli_bulk_errors.py | `dlpp job errors` on a Bulk job groups its failed rows | refused with the Bulk message |
| tests/unit/test_cli_bulk_errors.py | `dlpp job retry` on a Bulk job writes a retry table and sends nothing | refused |
| tests/unit/test_cli_bulk_errors.py | Both cover every part of a split plan | (with INT-119) |
| tests/unit/test_cli_bulk_errors.py | A job with no stored results says so and changes nothing | (guard) |
| tests/unit/test_cli_bulk_errors.py | A part points to the plan's job; no saved schema says how to get one | (added while building) |

## Done when

- [x] The tests above pass
- [x] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md` (dependency audit owed to CI)
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
