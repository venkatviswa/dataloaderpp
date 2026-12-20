# INT-131: Review a finished job's failures in the Load Advisor

- **Release:** 0.4.0 (MVP loader)
- **SPEC IDs:** §11.8 (Load Advisor), §11.3 (results and reconciliation), ADV-05, ADV-07, ADV-09, ADV-11, AC-35
- **ADRs touched:** ADR-014 (Load Advisor) gains a note that the Advisor can read a finished job's error codes and counts; no record values
- **Size:** two or three days part-time; split into a (service, CLI, past-failure warnings) and b (Advisor page and Jobs page button)
- **Status:** planned (added Dec 20, 2026 from Venkat: "Add it to 0.4.0", after his question "can failures go to load advisor so it can group by failure reasons and give analytics and how best to fix them" and his rule "That should be an option not a compulsion")
- **Mockup:** a new board on the canvas, drawn and shown to Venkat before the screen part is built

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

- [ ] Board for the Review in Advisor button, the failure review view and the setting: drawn and approved by Venkat before the screen part.

## Files that change

- src/dataloaderpp/application/advisor/failures.py
- src/dataloaderpp/application/advisor/__init__.py
- src/dataloaderpp/core/advisor.py
- src/dataloaderpp/core/preferences.py
- src/dataloaderpp/infrastructure/workspace/state_migrations.py (V14)
- src/dataloaderpp/infrastructure/workspace/store.py
- src/dataloaderpp/cli/commands/advise.py
- src/dataloaderpp/ui/jobs_page.py
- src/dataloaderpp/ui/advisor_page.py
- src/dataloaderpp/ui/advisor_view.py
- src/dataloaderpp/ui/settings_page.py
- src/dataloaderpp/ui/help/CLI_GUIDE.md
- tests/unit/test_failure_review.py
- tests/unit/test_cli_advise.py
- tests/gui/test_advisor_failures.py
- tests/security/test_failure_review_no_values.py

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_failure_review.py | groups by code and field with counts and input rows; split plan joins parts; unprocessed rows in their own group | ImportError: no `failures` module |
| tests/unit/test_failure_review.py | each known code gets its rule ID and suggestion; an unknown code says no rule | ImportError |
| tests/unit/test_failure_review.py | setting off keeps no summary; on keeps code, fields, counts only; next scenario for the object warns and cites the job; Clear removes them | ImportError |
| tests/unit/test_failure_review.py | 100,000 rows with 20,000 failures groups under a memory ceiling | ImportError |
| tests/unit/test_cli_advise.py | `dlpp advise failures` prints groups and suggestions, JSON keeps rule IDs | No such command: failures |
| tests/security/test_failure_review_no_values.py | no value or message text in groups, summaries, state, log or CLI output | ImportError |
| tests/gui/test_advisor_failures.py | Review in Advisor off for a running job or no failures; opens the review; nothing reaches the Advisor without the press | AttributeError: no button |

## Done when

- [ ] A synthetic 100,000 row job with 20,000 failures across five codes shows five groups with the right counts, rule IDs and suggestions
- [ ] Past-failure warnings appear only with the setting on, and Clear removes them
- [ ] `dlpp advise failures`, the Review in Advisor button and the Advisor view, matching the approved board
- [ ] Full gate green (`bash scripts/check.sh`)
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
