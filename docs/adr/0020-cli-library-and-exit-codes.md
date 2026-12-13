# ADR-0020: Typer for the CLI, and its exit codes

- **Status:** Accepted (Typer chosen by Venkat on December 13, 2026, "Use Typer"; exit codes set in INT-008)
- **Date:** December 13, 2026
- **SPEC:** CLI-01, CLI-05, CLI-07, CLI-08, AC-32; standards Profile A

## Context

`dlpp` is the first client of the application services and the harness every later service is tested through. Scripts and CI jobs will depend on its exit codes and `--json` output from the first command, so both are a public interface. Profile A gives five codes (0 success, 1 findings, 2 usage, 3 refused, 4 internal); CLI-07 asks for distinct codes for validation blocked, privacy gate blocked, identity mismatch, budget blocked, partial and unknown outcome, and AC-32 for a documented code when a write has no matching approval.

## Decision

The CLI uses Typer (MIT). Typer 0.29 carries its own copy of Click, so Click is not a separate dependency; Rich (MIT) comes with it. The code uses only Typer's public names (`typer.Exit`, `typer.Abort`, `typer.TyperException`), never the private Click copy.

Exit codes, defined once in `cli/exit_codes.py`:

| Code | Name | Meaning |
|---|---|---|
| 0 | SUCCESS | Done; warnings may still be printed |
| 1 | FINDINGS | It ran and found problems |
| 2 | USAGE | Unknown option, bad argument, or an argument that looks like a secret |
| 3 | REFUSED | A precondition failed and nothing was changed (includes a contract error and a cancel) |
| 4 | INTERNAL | An unexpected error; no exception text is shown |
| 10 | VALIDATION_BLOCKED | Validation blocks the run |
| 11 | PRIVACY_GATE_BLOCKED | The privacy gate blocks the run |
| 12 | IDENTITY_MISMATCH | Org ID or user does not match the binding |
| 13 | BUDGET_BLOCKED | API budget preflight blocks the run |
| 14 | APPROVAL_REQUIRED | No approval record matches the plan hash |
| 20 | PARTIAL | Some records committed, some did not |
| 21 | UNKNOWN_OUTCOME | The remote outcome cannot be confirmed |

Each typed error carries a stable `code`; `EXIT_FOR_ERROR` maps it to an exit code, and an unmapped error is INTERNAL. A test fails if a `DataLoaderError` class has no entry. Command functions never call `sys.exit`. `main()` refuses an argument that the INT-005 redactor would change, before any command runs and without echoing it (CLI-08).

A bad setting value, such as `DLPP_CLI_OUTPUT=yaml`, is a usage error (2, code `setting_invalid`); the message names the option or variable and never quotes the value.

Registry errors (INT-006) map the same way: `registry_conflict` (a duplicate active name, a second active production), `registry_not_found` and `registry_archived` are refusals (3), with messages that name the kind of entry and never its name; `registry_version` (a `registry.sqlite` from a newer app) is internal (4).

Workspace errors (INT-007): `workspace_not_found`, `workspace_scope` (another client's workspace, worded like not found), `workspace_mismatch`, `artifact_not_found`, `artifact_exists` and `artifact_integrity` are refusals (3); `workspace_version` is internal (4).

The output format follows STO-04: `--json` or `--text` on the command line, then `DLPP_CLI_OUTPUT`, then `[cli] output` in `preferences.toml`, then text. With JSON, every run prints one document on stdout: `{"ok": true, "exit_code": 0, "result": {...}}` or `{"ok": false, "exit_code": N, "error": "<code>", "message": "..."}`. With text, results go to stdout and one error line to stderr. A notice about a preferences file that was set aside goes to stderr in both formats.

## Consequences

Codes 0 to 4 match every other Profile A tool, so a caller that knows only those still reads success, findings, usage, refusal and crash correctly; 10 and up give CI jobs a reason without parsing text. Changing a value is a breaking change and needs a new ADR. Typer's bundled Click means a Typer upgrade can change parsing behaviour; the CLI tests pin the observable behaviour (exit codes, streams and JSON shape).
