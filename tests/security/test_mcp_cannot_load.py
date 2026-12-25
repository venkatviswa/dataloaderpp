"""INT-134: the MCP server can't approve, run, retry or export a load (SPEC §2: a person
keeps the load approval), and its modules import only what they need."""

from __future__ import annotations

import ast
import json
from pathlib import Path

from dataloaderpp.cli.main import build_app
from dataloaderpp.cli.mcp.server import McpServer, Outcome
from dataloaderpp.cli.mcp.tools import TOOLS

SRC = Path(__file__).resolve().parents[2] / "src" / "dataloaderpp" / "cli" / "mcp"
#: Commands that send, approve, write record values out, sign in or run SOQL.
NEVER = (
    ("plan", "approve"),
    ("run",),
    ("job", "retry"),
    ("job", "export"),
    ("export",),
    ("query",),
    ("login",),
    ("verify",),
    ("mcp",),
)
#: What the server's modules may import from the package.
ALLOWED = (
    "dataloaderpp.cli.main",
    "dataloaderpp.cli.mcp",
    "dataloaderpp.core.load_settings",
    "dataloaderpp.core.validation",
)


def test_no_tool_runs_a_command_that_loads_or_lets_values_out() -> None:
    for tool in TOOLS:
        for never in NEVER:
            assert tool.command[: len(never)] != never, tool.name


def test_every_tool_runs_a_real_command() -> None:
    import typer

    groups = {info.name: info.typer_instance for info in build_app().registered_groups}
    commands = {info.name for info in build_app().registered_commands}
    for tool in TOOLS:
        head, *rest = tool.command
        if rest:
            sub = groups[head]
            assert isinstance(sub, typer.Typer)
            assert rest[0] in {info.name for info in sub.registered_commands}, tool.name
        else:
            assert head in commands, tool.name


def test_a_call_naming_a_loading_command_is_refused() -> None:
    ran: list[list[str]] = []

    def runner(argv: object) -> Outcome:
        ran.append(list(argv))  # type: ignore[call-overload]
        return Outcome(0, "{}", "")

    server = McpServer(runner)
    server.handle(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}))
    for name in ("approve_plan", "plan_approve", "run", "run_load", "retry_job", "export", "query"):
        answer = json.loads(
            server.handle(
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 2,
                        "method": "tools/call",
                        "params": {"name": name, "arguments": {}},
                    }
                )
            )
            or ""
        )
        assert answer["error"]["code"] == -32602
    assert ran == []


def test_the_server_imports_only_the_cli_entry_and_the_protocol_types() -> None:
    for path in SRC.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for name in names:
                if name.startswith("dataloaderpp"):
                    assert name.startswith(ALLOWED), f"{path.name} imports {name}"
