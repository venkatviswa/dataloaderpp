# INT-045: CLI plan and interactive run (part 1: inspect, approve, reconcile)

- **Release:** 0.4.0 (MVP loader)
- **SPEC IDs:** CLI-05 (plans and runs; a run needs an approval bound to the plan hash, made by a person; `--yes`-style flags never approve), CLI-07 (JSON output and exit codes), AC-32 (a write without a matching approval fails with the documented exit code), §11.3 (results and retry from the terminal)
- **ADRs touched:** none
- **Size:** one day part-time, one commit for the code, one for the docs
- **Status:** in progress
- **Mockup:** none

## Why

The loader services exist (INT-033 to INT-040), but nothing in the terminal lets a person look at a frozen plan, approve it by typing its confirmation phrase, or see how a job ended and make a retry table. Creating a plan and running it need the target org's ID, binding and connection profile, which come from connecting (INT-023, waiting on the INT-003 sign-in reports). So this intent builds the half that works offline now, and the plan-create and run commands follow once INT-023 lands.

## Scope

- `src/dataloaderpp/cli/commands/plans.py` (new), `dlpp plan`:
  - `list`: the workspace's plans (ID, operation, target environment, rows, approved or not).
  - `show PLAN`: the frozen plan: hash, table, mapping hash, target, operation, API version, settings, approvals, and the phrase to type.
  - `approve PLAN`: shows the plan and its phrase, then reads the phrase typed at the terminal. Only an interactive terminal can approve: with no terminal on stdin it refuses with `approval_required` (exit 14) and records nothing. A wrong phrase records nothing and exits 14. There is no flag that approves. The approver is the operating-system user name; the method is `terminal`.
- `src/dataloaderpp/cli/commands/jobs.py` (new), `dlpp job`:
  - `list` and `show JOB`: state, API, counts, the Salesforce job ID and the result files (IDs and row counts).
  - `errors JOB`: the error groups (field, code, row count, first rows).
  - `retry JOB [--code CODE]...`: makes the retry table (INT-040) and prints its artifact ID, row count and the held rows by reason. A Bulk job needs the upload rebuilt from its plan, which needs the connected schema; until INT-023 it is refused with a message that says so.
- `src/dataloaderpp/bootstrap.py`: a `load_services` context that opens the registry once and yields the plan, job and reconcile services.
- `src/dataloaderpp/cli/main.py`: registers `plan` and `job`.
- Output: text and `--json` (CLI-07); no record value, only IDs, counts, codes and field names.

## Out of scope

- `dlpp plan create` and `dlpp run` (need the org ID, binding and profile from INT-023): part 2 of this intent, after INT-023.
- Headless writes with pre-approved plan hashes (DEC-06, V1).
- The Jobs and Errors screens (INT-042).

## Constraints

- The CLI calls application services only; it never opens infrastructure itself (composition root in `bootstrap.py`).
- No secret on the command line (CLI-08); no record value in output or logs.
- No new library.
- Tests that must not change: all existing tests.

## Decisions made before starting

- Split INT-045: the offline half now, plan-create and run after INT-023, because a plan needs the target org's ID, binding and profile that only connecting gives. Recorded in the thread on Dec 14.
- An approval needs a terminal on stdin. Piped input never approves, so a script cannot approve by echoing the phrase.

## Open questions

- None.

## Files that change

- src/dataloaderpp/cli/commands/plans.py
- src/dataloaderpp/cli/commands/jobs.py
- src/dataloaderpp/cli/main.py
- src/dataloaderpp/bootstrap.py
- src/dataloaderpp/cli/commands/_shared.py
- tests/unit/test_cli_plans.py
- tests/unit/test_cli_jobs.py
- tests/security/test_cli_approval_needs_a_person.py

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_cli_plans.py | list and show in text and JSON; approve with the right phrase at a terminal; wrong phrase, no terminal and an archived workspace refused with exit codes; unknown plan | no `plan` command |
| tests/unit/test_cli_jobs.py | list and show; errors; retry with and without codes; nothing to retry; a job that has not ended; a Bulk job refused until connected | no `job` command |
| tests/security/test_cli_approval_needs_a_person.py | no flag approves; piped input never approves; output holds no record value | no `plan` command |
