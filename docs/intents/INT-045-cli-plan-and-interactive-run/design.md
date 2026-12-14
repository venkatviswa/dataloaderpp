# INT-045 design

## Problem

CLI-05 asks for plan create, plan show and run from the terminal, with a run allowed only under an approval bound to the exact plan hash that a person made in the app or by typing a confirmation at the terminal. A plan needs the target org's ID, binding ID and connection profile ID, and those come only from connecting and verifying the org (INT-023), which waits on the INT-003 sign-in reports. The services for plans, jobs and reconciliation (INT-033, INT-036 to INT-040) already exist and work offline.

## Options considered

| Option | For | Against |
|---|---|---|
| Wait for INT-023 and build the whole intent then | One intent, one close | Nothing of the loader is usable from the terminal until sign-in lands |
| Build create and run now with the org details as options | Whole intent now | The org ID and binding would be typed by hand, not verified, which breaks the plan's identity check (CON-04) |
| Build the offline half now, create and run after INT-023 | Approve, inspect and retry work now; the identity rule stays intact | Two closes for one intent |

## Chosen approach

The offline half now. `dlpp plan list`, `show` and `approve`; `dlpp job list`, `show`, `errors` and `retry`. Plan create and run are part 2, after INT-023.

Approving is the one step that needs a person. The command refuses with `approval_required` (exit 14) before reading anything when stdin or stderr is not a terminal, so a script cannot pipe the phrase in. At a terminal it prints the plan and its phrase to stderr, reads one line from stdin and calls `PlanService.approve` with `ApprovalMethod.TERMINAL` and the operating-system user name (or "terminal user" when the system cannot say). A wrong or empty phrase is the service's `confirmation_mismatch` (exit 14) and records nothing. There is no option that approves; an unknown option is a usage error (exit 2). An archived workspace is refused before the prompt so nobody types a phrase in vain.

Errors and retry read an ended job's stored result files through `ReconcileService`. A Bulk job's results are matched to rows through its upload, which is rebuilt from the plan with the connected schema, so both commands refuse a Bulk job with `connection_needed` (exit 3) until INT-023. List and show work for every job.

## Interfaces

- `bootstrap.load_services(environ)` yields `LoadServices(registry, workspaces, plans, jobs, reconciler)` over one registry connection.
- `cli/commands/_shared.loader(ctx, workspace, client, unassigned)` yields the services, the workspace and its client ID.
- `cli/commands/plans.py`: `list`, `show`, `approve`. JSON: `plans`; `plan`, `environment`, `approvals`, `approved`, `phrase`; `approval`, `approved`.
- `cli/commands/jobs.py`: `list`, `show`, `errors`, `retry [--code CODE]...`. JSON: `jobs`; `header`, `job`, `events`, `results`; `outcomes`, `ambiguous`, `unmatched`, `groups`; `artifact_id`, `rows`, `retried`, `held`, `codes`.

## Risks and how the tests cover them

- A script approves by piping the phrase: `test_piped_input_never_approves`, `test_without_a_terminal_nothing_is_asked_or_recorded` (stdin untouched).
- A flag approves: `test_no_flag_approves` (five spellings, all usage errors, nothing recorded).
- A wrong phrase records an approval: `test_a_wrong_phrase_records_nothing`, `test_an_empty_answer_records_nothing`.
- Values reach the terminal: `test_plan_output_holds_no_record_value`, `test_job_output_holds_no_record_value` (cells of the table and the Salesforce message never printed).
- A Bulk job is matched wrongly without its upload: `test_a_bulk_job_needs_a_connection`.
