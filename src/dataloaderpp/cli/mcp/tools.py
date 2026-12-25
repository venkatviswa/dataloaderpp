"""The MCP server's fixed tool table (INT-134).

Each tool is one ``dlpp`` command with fixed words and a few named arguments. The table
is the whole surface: a tool that isn't here can't be called, and none of these approves a
plan, runs or retries a load, exports rows or runs a query (a person keeps the load
approval, SPEC §2). Arguments are checked against each tool's schema and become fixed
command-line arguments; no tool takes free command-line text.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Final

from dataloaderpp.core.load_settings import Adapter
from dataloaderpp.core.validation import FileKind

MAX_TEXT: Final = 4096


class Kind(StrEnum):
    TEXT = "text"
    PATH = "path"
    FLAG = "flag"


class ToolArgumentError(ValueError):
    """A tool's arguments don't fit its schema; the message names the argument, not its value."""


@dataclass(frozen=True, slots=True)
class Param:
    """One argument: positional when ``flag`` is None, else ``flag VALUE`` (or the bare flag
    for a ``Kind.FLAG`` set to true)."""

    name: str
    help: str
    kind: Kind = Kind.TEXT
    flag: str | None = None
    required: bool = False
    choices: tuple[str, ...] = ()

    def schema(self) -> dict[str, object]:
        if self.kind is Kind.FLAG:
            return {"type": "boolean", "description": self.help}
        made: dict[str, object] = {"type": "string", "description": self.help}
        if self.choices:
            made["enum"] = list(self.choices)
        else:
            made["minLength"] = 1
            made["maxLength"] = MAX_TEXT
        return made

    def words(self, value: object) -> list[str]:
        if self.kind is Kind.FLAG:
            if not isinstance(value, bool):
                raise ToolArgumentError(f"{self.name} must be true or false.")
            return [self.flag] if value and self.flag else []
        if not isinstance(value, str) or not value:
            raise ToolArgumentError(f"{self.name} must be a non-empty string.")
        if len(value) > MAX_TEXT:
            raise ToolArgumentError(f"{self.name} is longer than {MAX_TEXT} characters.")
        if value.startswith("-"):
            raise ToolArgumentError(f"{self.name} can't start with a dash.")
        if any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise ToolArgumentError(f"{self.name} can't hold a control character.")
        if self.choices and value not in self.choices:
            raise ToolArgumentError(f"{self.name} must be one of: {', '.join(self.choices)}.")
        if self.kind is Kind.PATH and not Path(value).is_absolute():
            raise ToolArgumentError(f"{self.name} must be an absolute path.")
        return [self.flag, value] if self.flag else [value]


WORKSPACE: Final = Param(
    "workspace", "The workspace's ID or name.", flag="--workspace", required=True
)
CLIENT: Final = Param(
    "client",
    "The client's ID or name. Give client, or unassigned for workspaces with no client.",
    flag="--client",
)
UNASSIGNED: Final = Param(
    "unassigned",
    "True for workspaces that belong to no client (instead of client).",
    Kind.FLAG,
    "--unassigned",
)


@dataclass(frozen=True, slots=True)
class ToolSpec:
    """One tool: its name, what it does, the command it runs and its arguments."""

    name: str
    title: str
    description: str
    command: tuple[str, ...]
    params: tuple[Param, ...] = ()
    read_only: bool = True
    open_world: bool = False
    one_of: tuple[str, ...] = field(default=())

    def input_schema(self) -> dict[str, object]:
        schema: dict[str, object] = {
            "type": "object",
            "properties": {param.name: param.schema() for param in self.params},
            "additionalProperties": False,
        }
        required = [param.name for param in self.params if param.required]
        if required:
            schema["required"] = required
        return schema

    def argv(self, arguments: Mapping[str, object]) -> list[str]:
        """The ``dlpp`` arguments for a call, positional ones in table order before options."""
        known = {param.name for param in self.params}
        extra = sorted(set(arguments) - known)
        if extra:
            raise ToolArgumentError(f"{self.name} has no argument {extra[0]}.")
        missing = [p.name for p in self.params if p.required and p.name not in arguments]
        if missing:
            raise ToolArgumentError(f"{self.name} needs {missing[0]}.")
        if self.one_of and sum(name in arguments for name in self.one_of) != 1:
            raise ToolArgumentError(f"{self.name} needs exactly one of {' or '.join(self.one_of)}.")
        positional: list[str] = []
        options: list[str] = []
        for param in self.params:
            if param.name in arguments:
                words = param.words(arguments[param.name])
                (options if param.flag else positional).extend(words)
        if any(param is CLIENT for param in self.params):
            named = "client" in arguments
            if named == (arguments.get("unassigned") is True):
                raise ToolArgumentError(
                    f"{self.name} needs client, or unassigned set to true for workspaces "
                    "with no client (not both)."
                )
        return [*self.command, *positional, *options]


_NO_LOAD: Final = " It never sends anything to Salesforce."

TOOLS: Final[tuple[ToolSpec, ...]] = (
    ToolSpec(
        "list_workspaces",
        "List workspaces",
        "List the workspaces, with each one's ID, name and client." + _NO_LOAD,
        ("workspace", "list"),
        (
            CLIENT,
            UNASSIGNED,
            Param("include_archived", "Also list archived workspaces.", Kind.FLAG, "--all"),
        ),
    ),
    ToolSpec(
        "show_workspace",
        "Show a workspace",
        "Show one workspace and the tables in it (IDs, row and column counts)." + _NO_LOAD,
        ("workspace", "show"),
        (Param("workspace", "The workspace's ID or name.", required=True), CLIENT, UNASSIGNED),
    ),
    ToolSpec(
        "profile_table",
        "Profile a table",
        "Profile a table: rows, duplicate rows and, per column, its type, nulls, blanks, "
        "distinct values and lengths. Counts only, never a value. Stores the profile in "
        "the workspace." + _NO_LOAD,
        ("profile",),
        (Param("table", "The table's artifact ID.", required=True), WORKSPACE, CLIENT, UNASSIGNED),
    ),
    ToolSpec(
        "check_file",
        "Check a recipe or mapping file",
        "Check a recipe, mapping or cross-reference overrides file against its published "
        "contract and list any problems by location." + _NO_LOAD,
        ("validate",),
        (
            Param("file", "Absolute path of the file.", Kind.PATH, required=True),
            Param(
                "kind",
                "What the file is.",
                flag="--kind",
                choices=tuple(kind.value for kind in FileKind),
            ),
        ),
    ),
    ToolSpec(
        "check_mapping",
        "Check a mapping against a table and org",
        "Check a mapping file against a table and the target environment's fields; reads "
        "the org's field list where it isn't cached, never writes.",
        ("mapping", "check"),
        (
            Param("mapping_file", "Absolute path of the mapping file.", Kind.PATH, required=True),
            Param("environment", "The target environment's ID.", required=True),
            WORKSPACE,
            Param("table", "The table's artifact ID.", flag="--table", required=True),
            CLIENT,
            UNASSIGNED,
        ),
        open_world=True,
    ),
    ToolSpec(
        "trace",
        "Where rows went",
        "Show where every input row went, stage by stage (import, prepare, validate, load), "
        "with the reason each group left, for a table or a job. Counts, reasons and field "
        "names only." + _NO_LOAD,
        ("trace",),
        (
            Param("table", "A table's artifact ID (or give job)."),
            Param("job", "A job's ID (or give table).", flag="--job"),
            WORKSPACE,
            CLIENT,
            UNASSIGNED,
        ),
        one_of=("table", "job"),
    ),
    ToolSpec(
        "advise",
        "Advise on a load scenario",
        "Advise on a load scenario file: object order, parent links, which API, API cost "
        "and what wasn't checked." + _NO_LOAD,
        ("advise", "scenario"),
        (Param("file", "Absolute path of the scenario file.", Kind.PATH, required=True),),
    ),
    ToolSpec(
        "review_failures",
        "Review a job's failures",
        "Group a finished job's failures by error code and field, with row numbers and a "
        "suggested fix per group. Codes and field names, never a value or Salesforce's "
        "message." + _NO_LOAD,
        ("advise", "failures"),
        (
            Param("job", "The job's ID.", required=True),
            WORKSPACE,
            CLIENT,
            UNASSIGNED,
            Param("by_code", "Group by error code only.", Kind.FLAG, "--by-code"),
        ),
    ),
    ToolSpec(
        "list_jobs",
        "List jobs",
        "List a workspace's load jobs with their status and counts." + _NO_LOAD,
        ("job", "list"),
        (WORKSPACE, CLIENT, UNASSIGNED),
    ),
    ToolSpec(
        "show_job",
        "Show a job",
        "Show one job: status, committed, failed and unsent counts, and its parts." + _NO_LOAD,
        ("job", "show"),
        (Param("job", "The job's ID.", required=True), WORKSPACE, CLIENT, UNASSIGNED),
    ),
    ToolSpec(
        "job_errors",
        "A job's errors",
        "List a job's failed rows by row number, error code and field." + _NO_LOAD,
        ("job", "errors"),
        (Param("job", "The job's ID.", required=True), WORKSPACE, CLIENT, UNASSIGNED),
    ),
    ToolSpec(
        "draft_plan",
        "Draft a load plan",
        "Check a load against the target org (read-only) and freeze its plan. Nothing is "
        "loaded: a person approves the plan at a terminal with `dlpp plan approve`, which "
        "no tool can do. Saves the mapping as the workspace's next version if it changed.",
        ("plan", "create"),
        (
            Param("environment", "The target environment's ID.", required=True),
            WORKSPACE,
            Param("table", "The table artifact to load.", flag="--table", required=True),
            Param("mapping", "Absolute path of the mapping file.", Kind.PATH, "--mapping", True),
            CLIENT,
            UNASSIGNED,
            Param(
                "api",
                "Use this API instead of the recommended one.",
                flag="--api",
                choices=tuple(adapter.value for adapter in Adapter),
            ),
            Param(
                "accept_unknown",
                "Plan even though the check left some results unknown (never a blocked check).",
                Kind.FLAG,
                "--accept-unknown",
            ),
        ),
        read_only=False,
        open_world=True,
    ),
    ToolSpec(
        "list_plans",
        "List plans",
        "List a workspace's load plans and whether each is approved." + _NO_LOAD,
        ("plan", "list"),
        (WORKSPACE, CLIENT, UNASSIGNED),
    ),
    ToolSpec(
        "show_plan",
        "Show a plan",
        "Show one load plan: target, operation, API, rows and approval state." + _NO_LOAD,
        ("plan", "show"),
        (Param("plan", "The plan's ID.", required=True), WORKSPACE, CLIENT, UNASSIGNED),
    ),
)

BY_NAME: Final[Mapping[str, ToolSpec]] = {tool.name: tool for tool in TOOLS}
