"""``dlpp mcp serve``: an MCP server over stdin and stdout (INT-134).

One JSON-RPC message per line, handled one at a time. Each tool runs its ``dlpp`` command
in this process with ``--json``, an empty stdin and its stdout and stderr captured, so a
command can neither read the protocol stream nor write to it. The answer is the
command's own JSON document, which holds counts, codes, field names and IDs, never a
record value (CLI-08). A person keeps the load approval: the tool table has no command
that approves, runs, retries or exports.
"""

from __future__ import annotations

import io
import json
import sys
from collections.abc import Callable, Mapping, Sequence
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
from typing import IO, Any, Final

from mcp_types import (
    CallToolResult,
    Implementation,
    InitializeResult,
    ListToolsResult,
    ServerCapabilities,
    TextContent,
    Tool,
    ToolAnnotations,
    ToolsCapability,
)
from mcp_types.jsonrpc import (
    INTERNAL_ERROR,
    INVALID_PARAMS,
    INVALID_REQUEST,
    METHOD_NOT_FOUND,
    PARSE_ERROR,
)
from mcp_types.version import HANDSHAKE_PROTOCOL_VERSIONS, LATEST_HANDSHAKE_VERSION

from dataloaderpp.cli.mcp.tools import BY_NAME, TOOLS, ToolArgumentError, ToolSpec

MAX_LINE: Final = 1024 * 1024
SERVER_NAME: Final = "dataloaderpp"
INSTRUCTIONS: Final = (
    "DataLoader++ tools read, check, trace and advise on local workspaces, and can draft a "
    "load plan. None of them loads data: a person approves a plan at a terminal with "
    "`dlpp plan approve` and runs it. Answers hold counts, codes, field names and IDs, "
    "never a record value."
)


def server_version() -> str:
    """The installed package version, as `dlpp --version` prints it."""
    try:
        return version("dataloaderpp")
    except PackageNotFoundError:  # pragma: no cover - only when run from an unbuilt tree
        return "0+unknown"


NO_JSON: Final = "The command gave no JSON answer."
TOO_LONG: Final = f"The message is longer than {MAX_LINE} bytes."


@dataclass(frozen=True, slots=True)
class Outcome:
    """What one ``dlpp`` command did: its exit code and what it printed."""

    exit_code: int
    stdout: str
    stderr: str


type Runner = Callable[[Sequence[str]], Outcome]


class _EmptyStdin:
    """Swap in an empty stdin while a command runs, so a prompt reads end-of-file."""

    def __enter__(self) -> None:
        self._saved = sys.stdin
        sys.stdin = io.StringIO("")

    def __exit__(self, *_: object) -> None:
        sys.stdin = self._saved


def run_in_process(environ: Mapping[str, str] | None = None) -> Runner:
    """A runner that calls ``dlpp`` in this process with ``--json``."""
    from dataloaderpp.cli.main import main  # here, not at import: main imports this module

    def run(argv: Sequence[str]) -> Outcome:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), _EmptyStdin():
            code = main(["--json", *argv], environ=environ)
        return Outcome(code, out.getvalue(), err.getvalue())

    return run


#: Fields of the 2026-07-28 stateless protocol that the handshake versions don't have.
_MODERN_ONLY: Final = ("resultType", "ttlMs", "cacheScope")


def _dump(model: Any) -> dict[str, Any]:
    made: dict[str, Any] = model.model_dump(mode="json", by_alias=True, exclude_none=True)
    for key in _MODERN_ONLY:
        made.pop(key, None)
    return made


def _tool(spec: ToolSpec) -> Tool:
    return Tool(
        name=spec.name,
        title=spec.title,
        description=spec.description,
        input_schema=spec.input_schema(),
        annotations=ToolAnnotations(
            title=spec.title,
            read_only_hint=spec.read_only,
            destructive_hint=False,
            idempotent_hint=spec.read_only,
            open_world_hint=spec.open_world,
        ),
    )


class _Refused(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class McpServer:
    """Answers MCP messages, one line at a time."""

    def __init__(self, runner: Runner, *, log: IO[str] | None = None) -> None:
        self._run = runner
        self._log = log
        self._initialized = False

    def handle(self, line: str) -> str | None:
        """Answer one message line; None for a notification, which gets no answer."""
        try:
            message = json.loads(line)
        except ValueError:
            return self._error(None, PARSE_ERROR, "The message isn't valid JSON.")
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return self._error(None, INVALID_REQUEST, "The message isn't a JSON-RPC 2.0 object.")
        method = message.get("method")
        has_id = "id" in message
        request_id = message.get("id")
        if not isinstance(method, str):
            return self._error(request_id if has_id else None, INVALID_REQUEST, "No method.")
        if not has_id:
            return None  # notifications/initialized, cancelled and the like need no answer
        if (
            request_id is None
            or isinstance(request_id, bool)
            or not isinstance(request_id, (str, int))
        ):
            return self._error(None, INVALID_REQUEST, "The request ID must be a string or number.")
        params = message.get("params") or {}
        if not isinstance(params, dict):
            return self._error(request_id, INVALID_PARAMS, "params must be an object.")
        try:
            result = self._dispatch(method, params)
        except _Refused as refused:
            return self._error(request_id, refused.code, refused.message)
        except Exception:  # noqa: BLE001 - the loop must keep serving
            return self._error(request_id, INTERNAL_ERROR, "The server hit an unexpected error.")
        return json.dumps({"jsonrpc": "2.0", "id": request_id, "result": result})

    def _dispatch(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        if method == "initialize":
            return self._initialize(params)
        if method == "ping":
            return {}
        if method in {"tools/list", "tools/call"} and not self._initialized:
            raise _Refused(INVALID_REQUEST, "Send initialize first.")
        if method == "tools/list":
            return _dump(ListToolsResult(tools=[_tool(spec) for spec in TOOLS]))
        if method == "tools/call":
            return self._call(params)
        raise _Refused(METHOD_NOT_FOUND, f"No method {method[:80]}.")

    def _initialize(self, params: dict[str, Any]) -> dict[str, Any]:
        asked = params.get("protocolVersion")
        version = asked if asked in HANDSHAKE_PROTOCOL_VERSIONS else LATEST_HANDSHAKE_VERSION
        self._initialized = True
        return _dump(
            InitializeResult(
                protocol_version=version,
                capabilities=ServerCapabilities(tools=ToolsCapability(list_changed=False)),
                server_info=Implementation(
                    name=SERVER_NAME, title="DataLoader++", version=server_version()
                ),
                instructions=INSTRUCTIONS,
            )
        )

    def _call(self, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        spec = BY_NAME.get(name) if isinstance(name, str) else None
        if spec is None:
            raise _Refused(INVALID_PARAMS, "No such tool.")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            raise _Refused(INVALID_PARAMS, "arguments must be an object.")
        try:
            argv = spec.argv(arguments)
        except ToolArgumentError as problem:
            raise _Refused(INVALID_PARAMS, str(problem)) from None
        outcome = self._run(argv)
        if self._log is not None and outcome.stderr:
            self._log.write(outcome.stderr)
        document = _last_json(outcome.stdout)
        if document is None:
            return _dump(
                CallToolResult(content=[TextContent(type="text", text=NO_JSON)], is_error=True)
            )
        return _dump(
            CallToolResult(
                content=[TextContent(type="text", text=json.dumps(document, ensure_ascii=False))],
                structured_content=document,
                is_error=outcome.exit_code != 0,
            )
        )

    @staticmethod
    def _error(request_id: object, code: int, message: str) -> str:
        return json.dumps(
            {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}
        )


def _last_json(text: str) -> dict[str, Any] | None:
    for line in reversed(text.splitlines()):
        if line.strip():
            try:
                found = json.loads(line)
            except ValueError:
                return None
            return found if isinstance(found, dict) else None
    return None


def serve(reader: IO[bytes], writer: IO[bytes], server: McpServer) -> None:
    """Read messages until the client closes stdin; answer each request on its own line."""
    while True:
        raw = reader.readline(MAX_LINE + 1)
        if not raw:
            return
        if len(raw) > MAX_LINE and not raw.endswith(b"\n"):
            while raw and not raw.endswith(b"\n"):  # drop the rest of the long line
                raw = reader.readline(MAX_LINE + 1)
            answer: str | None = McpServer._error(None, INVALID_REQUEST, TOO_LONG)
        else:
            text = raw.decode("utf-8", errors="replace").strip()
            if not text:
                continue
            answer = server.handle(text)
        if answer is not None:
            writer.write(answer.encode("utf-8") + b"\n")
            writer.flush()
