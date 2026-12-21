# INT-131: Review a finished job's failures in the Load Advisor

- **Release:** 0.4.0 (MVP loader)
- **SPEC IDs:** §11.8 (Load Advisor), §11.3 (results and reconciliation), ADV-05, ADV-07, ADV-09, ADV-11, AC-35
- **ADRs touched:** ADR-014 (Load Advisor) gains a note that the Advisor can read a finished job's error codes and counts; no record values
- **Size:** two or three days part-time; split into a (service, CLI, past-failure warnings) and b (Advisor page and Jobs page button)
- **Status:** done locally, Dec 21, 2026; owes a CI run (added Dec 20, 2026 from Venkat: "Add it to 0.4.0", after his question "can failures go to load advisor so it can group by failure reasons and give analytics and how best to fix them" and his rule "That should be an option not a compulsion"; built after his Dec 21 "Let's go ahead" on boards 31-32)
- **Mockup:** boards 31 (failure review) and 32 (Review in Advisor, Settings opt-in, past-failure line, CLI) on canvas page p11

## Why

The Jobs page already groups failed rows by error code with a short hint, and Create retry table hands them back for fixing. The Advisor only looks forward: it reads the schema and limits before a load and never sees how a load went. Venkat wants a feedback loop: failures grouped by reason, with how best to fix each group, and the next plan for the same object warned about what failed last time.

## Scope

- `application/advisor/failures.py` (new) `FailureReview` service: for one finished job (a split plan's parts together), reads the result files and journal the workspace already keeps (INT-038, INT-119, INT-122) and returns groups. No call to Salesforce.
  - Groups by error code and by field: each group has the code, the field API names Salesforce named, the row count, the share of failures, and the input row numbers (`__dlpp_row`). Rows Salesforce never processed form their own group.
  - Each group gets one fix suggestion from a fixed rule table, with a rule ID (ADV-07): a recipe step (for example trim, format a date, map a picklist value), a mapping change, a missing parent or owner (points to Match parent by and Match owner by), automation in the org (triggers, flows, validation rules), a record lock (retry with fewer parts or serial mode, ties to INT-124's hint), or retry as is. A code the table doesn't know says "No rule for this error yet" and the code, never a guess.
  - Groups never use the text of Salesforce's message, since it can quote record values; only the code and the field names.
- Past-failure warnings, opt-in: a preference, off by default, "Warn me about past failures when I plan a load". When on, finishing a job keeps a summary per object and operation (error code, field names, counts, job ID, date; no values, no row numbers), and the Advisor's next scenario for the same object and operation adds a warning line citing that job. Turning it off stops new summaries and hides the warnings; a button clears the kept summaries.
- `cli/commands/advise.py`: `dlpp advise failures JOB --workspace W --client C [--format text|json]` prints the groups with counts and suggestions, never a value (CLI-08). `--format json` keeps the rule IDs (ADV-11).
- `ui/jobs_page.py`: a "Review in Advisor" button on a finished job with failures. Nothing goes to the Advisor unless it is pressed.
- `ui/advisor_page.py`, `ui/advisor_view.py`: a failure review view on the Advisor page (groups, counts, fix suggestion, Show rows that lists input row numbers, and Create retry table for one group), plus the past-failure warning line in scenario advice when the setting is on.
- Settings page: the opt-in checkbox and Clear kept failure summaries.
- `docs/CLI_GUIDE.md` (and the bundled copy), `docs/FEATURES.md`, README Advisor section.

## Out of scope

- The LLM "ask why" layer (BACKLOG, V2, ADV-10).
- Changing a recipe or mapping for the user: suggestions only; the user applies them (ADV-09).
- Failures from REST jobs past what the journal keeps (same service; only Bulk results are tested here unless REST results share the path).

## Constraints

- Optional, never automatic (Venkat, Dec 20): the review opens only from its button or the CLI; past-failure warnings are off until turned on.
- Privacy: groups, summaries, CLI and log carry error codes, field API names, counts and input row numbers only, never a value or Salesforce's message text (ENC-06, CLI-08). Kept summaries hold no row numbers.
- Read-only (ADV-09): the review never writes to Salesforce and never changes a plan, recipe or mapping.
- Deterministic and traceable (ADV-07): same job gives the same groups; every suggestion cites its rule ID.
- Streams from the kept result files: a 100,000 row job with 20,000 failures groups in flat memory.
- New state table for summaries (V14) only when the setting is on; journal tables stay append-only.
- Tests that must not change: everything under `tests/security/`. Assertions that may change: none expected.

## Decisions made before starting

- Number: next free after INT-130, so INT-131, in the 0.4.0 table right after INT-130.
- Field names come from the `fields` part of Salesforce's error where it gives one, and from the code's own rule otherwise; the message text is never parsed into the group.
- The rule table starts with the codes the Jobs page already explains (INT-038) plus the ones in the synthetic test data, and grows by intent.

## Open questions

- [x] Board for the Review in Advisor button, the failure review view and the setting: boards 31-32, approved Dec 21 ("Let's go ahead").

## Files that change

- src/dataloaderpp/application/jobs/failure_review.py
- src/dataloaderpp/application/advisor/__init__.py
- src/dataloaderpp/application/advisor/service.py
- src/dataloaderpp/application/jobs/__init__.py
- src/dataloaderpp/application/jobs/reconcile.py
- src/dataloaderpp/core/advisor.py
- src/dataloaderpp/core/failure_review.py
- src/dataloaderpp/core/preferences.py
- src/dataloaderpp/core/reconcile.py
- src/dataloaderpp/infrastructure/workspace/state_migrations.py
- src/dataloaderpp/infrastructure/workspace/store.py
- src/dataloaderpp/bootstrap.py
- src/dataloaderpp/cli/main.py
- src/dataloaderpp/cli/exit_codes.py
- src/dataloaderpp/cli/commands/advise.py
- src/dataloaderpp/cli/commands/jobs.py
- src/dataloaderpp/ui/app.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/jobs_page.py
- src/dataloaderpp/ui/jobs_view.py
- src/dataloaderpp/ui/advisor_page.py
- src/dataloaderpp/ui/advisor_view.py
- src/dataloaderpp/ui/failure_review_view.py
- src/dataloaderpp/ui/failure_review_panel.py
- src/dataloaderpp/ui/settings_page.py
- src/dataloaderpp/ui/help/CLI_GUIDE.md
- src/dataloaderpp/ui/help/FEATURES.md
- tests/unit/test_failure_review.py
- tests/unit/test_cli_advise_failures.py
- tests/unit/test_workspace_store.py
- tests/gui/test_advisor_failures.py
- tests/gui/test_settings_page.py
- tests/security/test_failure_review_no_values.py
- docs/CLI_GUIDE.md
- docs/FEATURES.md
- docs/ARCHITECTURE.md
- docs/TEST_PLAN.md
- docs/adr/ADR-014-load-advisor.md
- CHANGELOG.md
- README.md
- docs/intents/INT-131-advisor-failure-review/intent.md
- docs/intents/INT-131-advisor-failure-review/evidence/red-run.md
- docs/intents/INT-131-advisor-failure-review/evidence/gates.md
- docs/intents/INT-131-advisor-failure-review/evidence/screenshots/INT-131-advisor-review-1440x900.png
- docs/intents/INT-131-advisor-failure-review/evidence/screenshots/INT-131-load-review-in-advisor-1440x900.png
- docs/intents/INT-131-advisor-failure-review/evidence/screenshots/INT-131-settings-load-advisor-card.png

## Departures

- **New core module.** The rule table, the group and summary contracts and the renderers are pure, so they live in a new `core/failure_review.py`. The two services (`FailureReviewService`, `FailureSummaries`) are in `application/jobs/failure_review.py`, not `application/advisor/failures.py` as planned: they read a job through `ReconcileService` and make a retry table, and the INT-041 read-only test keeps every advisor module away from the jobs and plans services (ADV-09). The advisor service only receives the summaries.
- **Reconcile hooks.** `core/reconcile.py` `retry_rows` takes `rows=` and `ReconcileService.create_retry` takes `only_rows=`, so a group's Create retry table goes through the Jobs page's own retry and holds saved and unknown rows back the same way. `ReconcileService` takes an `on_reconciled` callback, so a summary is kept when a job's results are first read, wherever that happens (Load page, CLI, Quick Load runner). Wired in `bootstrap.py`.
- **CLI shape.** `dlpp advise` became a command group with `scenario` as its default, so `dlpp advise FILE` works as before and `dlpp advise failures JOB` sits beside it (`cli/main.py`). `cli/commands/jobs.py` `_bulk_inputs` is renamed `bulk_inputs` so both commands rebuild a Bulk job's upload the same way. The CLI takes the full job ID; `--by-code` was added for the board's Group by choice. Three new error codes map to exit 3 in `cli/exit_codes.py`.
- **Rule chip.** The board's PAST-FAILURES chip cites ADV-05 with "past failures, job 7f3c21", since rule IDs follow `^[A-Z]{2,4}-\d{2}$`.
- **Rule table.** CANNOT_INSERT_UPDATE_ACTIVATE_ENTITY has a rule (FIX-TRIGGER: automation in the org), so the board's no-rule example would be another code, such as UNKNOWN_EXCEPTION. The lock suggestion leaves out the board's "part 2 was retried 12 times" count; INT-124's diagnosis on the Load page has it.
- **Where the warnings show.** The past-failure line shows in the Advisor page's scenario advice, which knows the workspace. `dlpp advise FILE` has no workspace, so it never warns.
- **Job card words.** The review's job card names the object and operation ("Contact insert · UAT · ⚠ Partial · …"), since a job has no title of its own; the board's "Contact upsert v4" is a mapping name.
- **Biggest group.** The stat card names the fix kind ("54% missing parent"), or the code when it has no rule.
- **Back to the job and an empty review.** Back to the job opens the job again on the Load page. Choosing Review a finished job with no job open shows how to open one, since the board only draws the view opened from the Load page.
- **Review in Advisor off states.** Beside the board's two, the button is off with "Every row went in, so there's nothing to review." and, on one part of a split load, with a line that points to the load's first job. It stays on the page and is off with its reason, rather than hidden.
- **Settings count.** "N kept, from N jobs" counts the summaries for the current client across its workspaces, archived ones included, and Clear clears the same set.
- **Test files.** The CLI cases are in a new `tests/unit/test_cli_advise_failures.py` (they need the jobs fixture), not `test_cli_advise.py`. `test_workspace_store.py` drops the new table in its old-schema migration case, and `test_settings_page.py` lists the new card.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_failure_review.py | groups by code and field with counts and input rows; split plan joins parts; unprocessed rows in their own group | ImportError: no `failures` module |
| tests/unit/test_failure_review.py | each known code gets its rule ID and suggestion; an unknown code says no rule | ImportError |
| tests/unit/test_failure_review.py | setting off keeps no summary; on keeps code, fields, counts only; next scenario for the object warns and cites the job; Clear removes them | ImportError |
| tests/unit/test_failure_review.py | 100,000 rows with 20,000 failures groups under a memory ceiling | ImportError |
| tests/unit/test_cli_advise_failures.py | `dlpp advise failures` prints groups and suggestions, JSON keeps rule IDs and row numbers, `--by-code`, refusals, no value in output | No such command: failures |
| tests/security/test_failure_review_no_values.py | no value or message text in groups, summaries, state, log or CLI output | ImportError |
| tests/gui/test_advisor_failures.py | Review in Advisor off for a running job or no failures; opens the review as on board 31; Show rows, Copy row numbers, a group's retry table; Group by; exports; Review that job from a past-failure line; Settings opt-in and Clear | AttributeError: no button |

## Done when

- [x] A synthetic 100,000 row job with 20,000 failures across five codes shows five groups with the right counts, rule IDs and suggestions
- [x] Past-failure warnings appear only with the setting on, and Clear removes them
- [x] `dlpp advise failures`, the Review in Advisor button and the Advisor view, matching the approved board
- [x] Full gate green (`bash scripts/check.sh`), apart from the dependency audit, which can't reach its server here and runs in CI
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
