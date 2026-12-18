# INT-120: Errors and retry for Bulk jobs from the CLI

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** §11.3, §11.4, AC-12
- **ADRs touched:** none
- **Size:** one to two days part-time
- **Status:** planned (after INT-119)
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

- None yet.

## Files that change

- src/dataloaderpp/cli/commands/jobs.py
- src/dataloaderpp/core/reconcile.py
- src/dataloaderpp/application/jobs/reconcile.py
- src/dataloaderpp/application/jobs/service.py
- BUILD_PLAN.md
- BUILD_STATUS.md
- CHANGELOG.md
- tests/unit/*.py
- docs/**

## Tests first (proposed)

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_cli_bulk_errors.py | `dlpp job errors` on a Bulk job groups its failed rows | refused with the Bulk message |
| tests/unit/test_cli_bulk_errors.py | `dlpp job retry` on a Bulk job writes a retry table and sends nothing | refused |
| tests/unit/test_cli_bulk_errors.py | Both cover every part of a split plan | (with INT-119) |
| tests/unit/test_cli_bulk_errors.py | A job with no stored results says so and changes nothing | (guard) |

## Done when

- [ ] The tests above pass
- [ ] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
