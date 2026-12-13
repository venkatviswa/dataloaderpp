# Profile A: scripts, batch utilities and CLI applications

Read this when the project's main interface is a command line.

**Profile A — scripts, batch utilities, and CLI applications.** Start with the universal baseline. Add `pydantic-settings` for multiple environments or settings, Typer for multiple commands, Rich for friendly progress/status, HTTPX for network integrations, and structlog only when searchable event logs are required. Keep a simple script simple; a one-function CLI does not need five architecture layers.

## The CLI contract

A command line is an interface that scripts, CI jobs and coding agents depend on. Treat its exit codes, streams and output shape as a public API.

### Exit codes

Use one scheme across every tool, so a caller can tell "it ran and found problems" from "it would not run" from "it crashed":

| Code | Meaning | Examples |
|---|---|---|
| 0 | Success | Warnings may still be printed |
| 1 | It ran and found problems | Lint errors, validation findings, failed rows |
| 2 | Usage error | Unknown option, conflicting flags, a malformed argument |
| 3 | Refused: a precondition failed and **nothing was changed** | Name already taken, dirty working tree, missing optional extra, plan not approved |
| 4 | Internal error | An unexpected exception |

- Python exits 1 on an uncaught exception, so a crash must be caught at the top and mapped to 4. Otherwise a crash reads as a finding.
- Click and Typer already use 2 for usage errors; keep that.
- Map errors to exit codes **in one place**. Each typed error class carries its code; command functions never call `sys.exit` themselves.
- An existing tool with a different scheme keeps it. Changing exit codes is a breaking change.

### Streams and output

- **stdout is for the result; stderr is for diagnostics**, progress and logs. A caller must be able to pipe stdout into another program.
- **Offer `--json` on every command** that returns data. Print exactly one JSON document, built from the same result object as the text output so the two cannot disagree:

  ```json
  { "ok": true, "exit_code": 0, "result": { } }
  { "ok": false, "exit_code": 3, "error": "AlreadyExistsError", "message": "..." }
  ```

- Error text is one line a person can act on: what was refused, why, and what to do. A traceback appears only under `--json` or a debug flag.
- No colour or progress animation when stdout is not a terminal; honour `NO_COLOR`.
- Never print a secret, a token or a matched secret-scan value, even in an error.

### Behaviour

- **No prompts by default.** Every command must run unattended. Interactive confirmation is opt-in, and only when stdin is a terminal.
- **Plan before change.** A command that moves, replaces or deletes prints its plan and acts only with `--apply` (or the reverse convention, `--dry-run`, used consistently across the tool).
- **Safe to re-run.** Running a command twice gives the same result or a clear "already exists" refusal.
- **Refuse rather than half-do.** Validate everything first, then write. On a refusal the working tree is exactly as it was.
- **Context from the current directory**, with an explicit override (`--root DIR`). Never depend on the caller's working directory being the repository root.
- **Configuration precedence:** command-line flag, then environment variable, then config file, then default. Document it once.
- **Paths:** config under `$XDG_CONFIG_HOME` (or the platform equivalent), never beside the installed package. Expand `~` deliberately, not implicitly.
- `--version` and `--help` on every command; help text states defaults.

### Structure

- Command functions are thin: parse arguments, call a core function that returns a typed result, render it. No business logic in a command function.
- Import heavy or optional dependencies lazily, inside the command that needs them, so `--help` stays fast and a missing extra produces a clear refusal naming the install command.
- A subprocess call lives in an adapter, with an argument list, `shell=False`, `check=True` and a timeout.

### Tests

- Test the core functions directly; they return objects.
- Test each command through the framework's runner for exit code, stdout, stderr and `--json` shape.
- One test per error class asserting its exit code, and one asserting an unexpected exception gives 4 with no traceback in text mode.
- At least one end-to-end test runs the **installed** entry point in a subprocess.
