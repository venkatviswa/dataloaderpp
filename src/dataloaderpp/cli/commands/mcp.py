"""`dlpp mcp serve` (INT-134): DataLoader++ as an MCP server over stdio.

An MCP client (a coding agent or assistant) starts ``dlpp mcp serve`` and talks to it on
stdin and stdout. The tools read, check, trace and advise, and can draft a plan; none of
them approves or runs a load, which stays with a person at a terminal.
"""

from __future__ import annotations

import sys

import typer

from dataloaderpp.cli.mcp.server import McpServer, run_in_process, serve
from dataloaderpp.cli.output import state_of

app = typer.Typer(
    help="Run DataLoader++ as an MCP server for coding agents and assistants.",
    no_args_is_help=True,
)


@app.command("serve")
def serve_stdio(ctx: typer.Context) -> None:
    """Speak MCP on stdin and stdout until the client closes the pipe. The tools read,
    check, trace and advise, and can draft a plan; approving and running a load stays
    with a person (`dlpp plan approve`, `dlpp run`)."""
    reader, writer = sys.stdin.buffer, sys.stdout.buffer
    server = McpServer(run_in_process(state_of(ctx).environ), log=sys.stderr)
    serve(reader, writer, server)
