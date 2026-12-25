# INT-134: MCP server over stdio

- **Release:** 0.5.0 (traceability, MCP and test data)
- **SPEC IDs:** §2 row "Headless CLI" (MCP server over stdio, 0.5.0, a person keeps the load approval), §4 diagram (SDK or MCP), CLI-01, CLI-04, CLI-08 (no values in output), REL-03
- **ADRs touched:** none
- **Size:** two to three days part-time
- **Status:** in progress, Dec 25, 2026 (moved from the backlog into 0.5.0 by Venkat, Dec 25: "Yes, add all three", "Yes, send it", "Can you start building 0.5 meanwhile ?"; library "mcp-types only", Dec 25)
- **New library:** `mcp-types` (MIT, from the official modelcontextprotocol/python-sdk; needs only pydantic and typing-extensions). Venkat picked it on Dec 25 over the full `mcp` SDK, which would bring a web server, HTTP client, telemetry and more.

## Why

People already use coding agents and assistants (Claude Code, Claude Desktop and others) next to DataLoader++. Today the agent has to shell out to `dlpp` and parse text. An MCP server lets the agent call DataLoader++'s read, check and advise commands as tools, with the same answers `dlpp --json` gives, while the load itself still needs a person to type the plan's approval code.

## Scope

- `dlpp mcp serve` (new command): speaks MCP over stdin and stdout, one JSON-RPC message per line, for as long as the client keeps the pipe open. Handshake protocol versions from `mcp_types.version` (2024-11-05 through 2025-11-25); the server answers with the client's version when it knows it, else the newest one it knows.
- Methods: `initialize`, `notifications/initialized`, `ping`, `tools/list`, `tools/call`. Anything else is "method not found".
- `cli/mcp/` (new): the loop (`server.py`), the fixed tool table (`tools.py`). Each tool runs one `dlpp` command in the same process with `--json`, its stdin empty and its stdout and stderr captured, so a command can never read from or write to the protocol stream. The tool result is the command's JSON document; a non-zero exit sets `isError`.
- Tools (all read, check, advise or draft; none sends anything to Salesforce):
  - `list_workspaces`, `show_workspace` (its tables)
  - `profile_table`
  - `check_file` (a recipe, mapping or overrides file against its contract), `check_mapping`
  - `trace` (where every row went, for a table or a job; INT-133)
  - `advise` (a scenario file), `review_failures` (a finished job; INT-131)
  - `list_jobs`, `show_job`, `job_errors`
  - `draft_plan` (`dlpp plan create`: checks the load against the org read-only and freezes a plan), `list_plans`, `show_plan`
- A tool's arguments go through a JSON schema and become fixed `dlpp` arguments; no tool takes free command-line text, and a value that starts with `-` or holds a control character is refused.
- CLI guide: how to add the server to an MCP client (`"command": "dlpp", "args": ["mcp", "serve"]`).

## Out of scope

- Approving a plan, running or retrying a load, exporting rows, running a query, signing in, and creating, archiving or assigning clients, environments and workspaces. None of these is a tool, so an agent can't do them through this server.
- MCP resources, prompts, sampling, HTTP transport and the 2026-07-28 stateless protocol.
- An MCP server inside the desktop app.

## Constraints

- A person keeps the load approval: no tool reaches `plan approve`, `run`, `job retry`, `job export`, `export` or `query`; a security test reads the tool table and the server's imports.
- Privacy: tools return only what `dlpp --json` returns, which holds counts, codes, field names and IDs, never a record value or Salesforce's message (CLI-08). Logs keep the redactor.
- Strict privacy workspaces still refuse connected writes (REL-03); `draft_plan` refuses where `dlpp plan create` refuses.
- Bounded input: a message over 1 MiB is refused without being parsed.
- `mcp_types` is imported only under `cli/mcp/` (a new import contract).

## Done when

- A client can initialize, list the tools and call each one; answers match `dlpp --json` for the same arguments.
- Unknown methods, unknown tools, bad arguments, too-long lines and invalid JSON get the right JSON-RPC errors, and the server keeps running.
- No tool can approve, run, retry or export; the security test passes.
- A command that would prompt gets an empty stdin and is refused, without reading the protocol stream.
- Unit and security tests pass; full gate green before the intent closes.
