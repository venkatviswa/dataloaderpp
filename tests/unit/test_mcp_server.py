"""INT-134: `dlpp mcp serve` speaks MCP on stdio, and each tool answers as `dlpp --json`."""

from __future__ import annotations

import io
import json
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest

import tests.plan_setup as plan_setup
from dataloaderpp.cli.mcp.server import (
    INSTRUCTIONS,
    MAX_LINE,
    McpServer,
    Outcome,
    run_in_process,
    serve,
)
from dataloaderpp.cli.mcp.tools import TOOLS
from tests.unit.test_cli_jobs import Cli
from tests.unit.test_reconcile_service import FIVE, Setup

INIT = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"},
    },
}


class Recorder:
    def __init__(self, outcome: Outcome | None = None) -> None:
        self.calls: list[list[str]] = []
        self.outcome = outcome or Outcome(0, '{"ok": true, "exit_code": 0, "result": {}}\n', "")

    def __call__(self, argv: Sequence[str]) -> Outcome:
        self.calls.append(list(argv))
        return self.outcome


def _ask(server: McpServer, method: str, params: dict[str, Any] | None = None, id_: int = 2) -> Any:
    message: dict[str, Any] = {"jsonrpc": "2.0", "id": id_, "method": method}
    if params is not None:
        message["params"] = params
    answer = server.handle(json.dumps(message))
    assert answer is not None
    return json.loads(answer)


def _ready(runner: Recorder | None = None) -> tuple[McpServer, Recorder]:
    made = runner or Recorder()
    server = McpServer(made)
    assert server.handle(json.dumps(INIT)) is not None
    assert (
        server.handle(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"})) is None
    )
    return server, made


def test_initialize_answers_the_clients_version_and_says_who_approves() -> None:
    server = McpServer(Recorder())
    answer = json.loads(server.handle(json.dumps(INIT)) or "")
    result = answer["result"]
    assert answer["id"] == 1
    assert result["protocolVersion"] == "2025-06-18"
    assert result["serverInfo"]["name"] == "dataloaderpp"
    assert result["capabilities"]["tools"] == {"listChanged": False}
    assert result["instructions"] == INSTRUCTIONS
    assert "a person approves" in INSTRUCTIONS


def test_an_unknown_version_gets_the_newest_handshake_version() -> None:
    server = McpServer(Recorder())
    asked = {**INIT, "params": {**INIT["params"], "protocolVersion": "1999-01-01"}}  # type: ignore[dict-item]
    result = json.loads(server.handle(json.dumps(asked)) or "")["result"]
    assert result["protocolVersion"] == "2025-11-25"


def test_tools_wait_for_initialize() -> None:
    server = McpServer(Recorder())
    assert _ask(server, "tools/list")["error"]["code"] == -32600
    assert _ask(server, "ping") == {"jsonrpc": "2.0", "id": 2, "result": {}}


def test_tools_list_names_every_tool_with_its_schema() -> None:
    server, _ = _ready()
    tools = _ask(server, "tools/list")["result"]["tools"]
    assert [tool["name"] for tool in tools] == [spec.name for spec in TOOLS]
    profile = next(tool for tool in tools if tool["name"] == "profile_table")
    assert profile["inputSchema"]["required"] == ["table", "workspace"]
    assert profile["inputSchema"]["additionalProperties"] is False
    assert profile["annotations"]["readOnlyHint"] is True
    draft = next(tool for tool in tools if tool["name"] == "draft_plan")
    assert draft["annotations"]["readOnlyHint"] is False
    assert draft["annotations"]["destructiveHint"] is False
    assert "dlpp plan approve" in draft["description"]


def test_answers_hold_only_handshake_fields() -> None:
    server, _ = _ready()
    listed = _ask(server, "tools/list")["result"]
    called = _ask(
        server, "tools/call", {"name": "list_workspaces", "arguments": {"unassigned": True}}
    )["result"]
    for result in (listed, called):
        assert not {"resultType", "ttlMs", "cacheScope"} & set(result)


def test_unassigned_workspaces_are_reached_with_the_flag() -> None:
    server, runner = _ready()
    _ask(
        server,
        "tools/call",
        {"name": "list_jobs", "arguments": {"workspace": "W", "unassigned": True}},
    )
    assert runner.calls == [["job", "list", "--workspace", "W", "--unassigned"]]


def test_a_call_runs_the_command_and_returns_its_json() -> None:
    doc = {"ok": True, "exit_code": 0, "result": {"rows": 5}}
    server, runner = _ready(Recorder(Outcome(0, json.dumps(doc) + "\n", "")))
    result = _ask(
        server,
        "tools/call",
        {
            "name": "profile_table",
            "arguments": {"table": "art_1", "workspace": "Q4", "client": "Acme"},
        },
    )["result"]
    assert runner.calls == [["profile", "art_1", "--workspace", "Q4", "--client", "Acme"]]
    assert result["isError"] is False
    assert result["structuredContent"] == doc
    assert json.loads(result["content"][0]["text"]) == doc


def test_a_failing_command_is_a_tool_error_not_a_protocol_error() -> None:
    doc = {"ok": False, "exit_code": 3, "error": "not_found", "message": "No such table."}
    server, _ = _ready(Recorder(Outcome(3, json.dumps(doc) + "\n", "")))
    answer = _ask(
        server,
        "tools/call",
        {"name": "trace", "arguments": {"table": "art_1", "workspace": "Q4", "unassigned": True}},
    )
    assert answer["result"]["isError"] is True
    assert answer["result"]["structuredContent"]["error"] == "not_found"


def test_a_command_with_no_json_says_so() -> None:
    server, _ = _ready(Recorder(Outcome(0, "plain text\n", "")))
    result = _ask(
        server, "tools/call", {"name": "list_workspaces", "arguments": {"client": "Acme"}}
    )["result"]
    assert result["isError"] is True
    assert result["content"][0]["text"] == "The command gave no JSON answer."


# Absolute on every system: "/a.toml" has no drive letter, so Windows calls it relative.
_ABSOLUTE = str(Path("/a.toml").resolve())


@pytest.mark.parametrize(
    ("params", "word"),
    [
        ({"name": "approve_plan", "arguments": {}}, "No such tool"),
        ({"name": "run", "arguments": {}}, "No such tool"),
        ({"name": "profile_table", "arguments": {"workspace": "Q4"}}, "needs table"),
        ({"name": "profile_table", "arguments": {"table": "--all", "workspace": "Q4"}}, "dash"),
        (
            {"name": "profile_table", "arguments": {"table": "a", "workspace": "Q4", "x": 1}},
            "no argument",
        ),
        ({"name": "profile_table", "arguments": "table"}, "must be an object"),
        ({"name": "check_file", "arguments": {"file": "relative.toml"}}, "absolute path"),
        ({"name": "check_file", "arguments": {"file": _ABSOLUTE, "kind": "zip"}}, "one of"),
        ({"name": "trace", "arguments": {"workspace": "Q4"}}, "exactly one of"),
        ({"name": "list_jobs", "arguments": {"workspace": "Q4"}}, "needs client, or unassigned"),
        (
            {
                "name": "list_jobs",
                "arguments": {"workspace": "Q4", "client": "A", "unassigned": True},
            },
            "not both",
        ),
        (
            {"name": "show_job", "arguments": {"job": "a\nb", "workspace": "Q4"}},
            "control character",
        ),
    ],
)
def test_bad_calls_are_refused_and_nothing_runs(params: dict[str, Any], word: str) -> None:
    server, runner = _ready()
    error = _ask(server, "tools/call", params)["error"]
    assert error["code"] == -32602
    assert word in error["message"]
    assert runner.calls == []


def test_protocol_errors_keep_the_server_running() -> None:
    server, _ = _ready()
    assert json.loads(server.handle("{not json") or "")["error"]["code"] == -32700
    assert json.loads(server.handle("[1, 2]") or "")["error"]["code"] == -32600
    assert _ask(server, "resources/list")["error"]["code"] == -32601
    assert _ask(server, "ping")["result"] == {}


def test_serve_reads_lines_and_drops_a_too_long_one() -> None:
    server = McpServer(Recorder())
    lines = [
        json.dumps(INIT).encode(),
        b"x" * (MAX_LINE + 10),
        b"",
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}).encode(),
        json.dumps({"jsonrpc": "2.0", "id": 7, "method": "ping"}).encode(),
    ]
    out = io.BytesIO()
    serve(io.BytesIO(b"\n".join(lines) + b"\n"), out, server)
    answers = [json.loads(line) for line in out.getvalue().splitlines()]
    assert [a.get("id") for a in answers] == [1, None, 7]
    assert "longer than" in answers[1]["error"]["message"]


@pytest.fixture
def cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Iterator[Cli]:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    setup = Setup(tmp_path)
    yield Cli(setup, capsys)
    setup.close()


def test_in_process_answers_match_dlpp_json(cli: Cli) -> None:
    job_id = cli.mixed()
    server = McpServer(run_in_process(cli.env))
    server.handle(json.dumps(INIT))
    arguments = {"job": job_id, "workspace": "Q4", "client": "Acme"}
    result = _ask(server, "tools/call", {"name": "trace", "arguments": arguments})["result"]
    cli.capsys.readouterr()
    expected = cli.json("trace", "--job", job_id, "--workspace", "Q4", "--client", "Acme")
    assert result["structuredContent"] == expected
    assert result["isError"] is False
    for value in ("Ann", "555-0100"):
        assert value not in json.dumps(result)


def test_a_command_never_reads_the_protocol_stream(
    cli: Cli, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sys

    monkeypatch.setattr(sys, "stdin", io.StringIO("secret line the client sent\n"))
    run = run_in_process(cli.env)
    import typer

    from dataloaderpp.cli import main as cli_main

    app = cli_main.build_app()

    @app.command("ask")
    def ask() -> None:
        typer.echo(json.dumps({"ok": True, "exit_code": 0, "result": {"read": sys.stdin.read()}}))

    monkeypatch.setattr(cli_main, "APP", app)
    outcome = run(["ask"])
    assert json.loads(outcome.stdout)["result"]["read"] == ""
    assert sys.stdin.read() == "secret line the client sent\n"


def test_job_tools_hold_no_record_value(cli: Cli) -> None:
    job_id = cli.mixed()
    server = McpServer(run_in_process(cli.env))
    server.handle(json.dumps(INIT))
    scope = {"workspace": "Q4", "client": "Acme"}
    for name, arguments in (
        ("show_job", {"job": job_id, **scope}),
        ("job_errors", {"job": job_id, **scope}),
        ("list_plans", scope),
        ("profile_table", {"table": cli.setup.table.id, **scope}),
        ("show_workspace", {"workspace": "Q4", "client": "Acme"}),
    ):
        result = _ask(server, "tools/call", {"name": name, "arguments": arguments})["result"]
        assert result["isError"] is False, (name, result)
        for value in ("Ann", "555-0100"):
            assert value not in json.dumps(result), name


def test_dlpp_mcp_serve_speaks_on_stdio(cli: Cli) -> None:
    import os
    import subprocess
    import sys

    messages = [
        INIT,
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "list_workspaces", "arguments": {"client": "Acme"}},
        },
    ]
    done = subprocess.run(
        [sys.executable, "-c", "from dataloaderpp.cli.main import run; run()", "mcp", "serve"],
        input="".join(json.dumps(m) + "\n" for m in messages),
        capture_output=True,
        text=True,
        timeout=60,
        env={**os.environ, **cli.env},
        check=False,
    )
    assert done.returncode == 0, done.stderr
    answers = [json.loads(line) for line in done.stdout.splitlines()]
    assert [a["id"] for a in answers] == [1, 2, 3]
    workspaces = answers[2]["result"]["structuredContent"]
    assert workspaces["ok"] is True
    assert "Q4" in json.dumps(workspaces)
