"""Salesforce write guard: a Claude Code PreToolUse hook that stops org writes and live tests.

Standard library only, Python 3.9 or later. ain-kit ships a byte copy of this file in new
projects as ``scripts/ain/sf_guard.py``; ``ain init --with sf-guard`` wires it into
``.claude/settings.json``. The idea comes from the production gate hook in
github.com/bashebr/ai-native-sdlc (MIT License, Copyright (c) 2026 AI-Native SDLC contributors;
see THIRD_PARTY_NOTICES.md); the Salesforce rules are ain-kit's own.

It blocks (exit 2, reason on stderr, never the command itself):
- ``sf``/``sfdx`` commands that write to an org: data create/update/delete/upsert/import,
  apex run, project deploy, source push, org create/delete/assign, package install, user
  password, ``api request`` with a write method or GraphQL, and their ``force:`` colon forms;
- ``curl``/``wget`` sending data or a write method to a Salesforce host;
- live tests: ``pytest -m live``, ``--live``, ``--run-live``, or a ``*LIVE*=1`` variable;
- the agent writing ``.claude/sf-guard-approval``, ``.claude/settings*.json`` or this file.
Read-only commands (sf data query, sf org list, sf project retrieve) pass. A command that
mentions sf, pytest or curl but can't be parsed is blocked.

Approve one Claude Code session from your own terminal (the block message prints the id):
    printf 'session: <id>\\n' > .claude/sf-guard-approval
Delete the file to take it back. ``AIN_SF_GUARD=off`` turns the guard off.
Try a command without Claude Code: ``python scripts/ain/sf_guard.py --check "sf org list"``.
This is a seatbelt for an agent, not a sandbox: a program the agent writes can still call
Salesforce.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
from pathlib import Path
from typing import Any

APPROVAL = ".claude/sf-guard-approval"
SF_WRITE_WORDS = {
    "activate",
    "assign",
    "create",
    "deactivate",
    "delete",
    "deploy",
    "execute",
    "harddelete",
    "import",
    "insert",
    "install",
    "promote",
    "publish",
    "push",
    "resume",
    "run",
    "uninstall",
    "update",
    "upsert",
}
SALESFORCE_HOSTS = ("salesforce.com", "force.com", "salesforce-sites.com", "cloudforce.com")
CURL_DATA_FLAGS = ("-d", "-F", "-T", "--form", "--upload-file", "--json")
WGET_DATA_FLAGS = ("--post-data", "--post-file", "--body-data", "--body-file")
LIVE_VARIABLE = re.compile(r"^[A-Z0-9_]*LIVE[A-Z0-9_]*=(1|true|yes|on)$", re.IGNORECASE)
LIVE_MARK = re.compile(r"(?<!not )\blive\b")
SHELLS = {"bash", "sh", "zsh", "dash"}
MENTIONS = re.compile(r"\b(sf|sfdx|pytest|curl|wget)\b|LIVE")
PROTECTED = (APPROVAL, ".claude/settings.json", ".claude/settings.local.json")

Reason = tuple[str, bool]  # (what was blocked, True if it protects the guard itself)


def _name(token: str) -> str:
    base = re.split(r"[\\/]", token)[-1].lower()
    for suffix in (".cmd", ".exe", ".ps1"):
        if base.endswith(suffix):
            base = base[: -len(suffix)]
    return base


def _segments(command: str) -> list[list[str]]:
    lexer = shlex.shlex(command.replace("\n", " ; ").replace("`", " ; "), posix=True,
                        punctuation_chars=True)  # fmt: skip
    lexer.whitespace_split = True
    segments: list[list[str]] = [[]]
    for token in lexer:
        if token and set(token) <= set("();|&<>"):
            segments.append([])
        else:
            segments[-1].append(token)
    return [segment for segment in segments if segment]


def _method(tokens: list[str]) -> str | None:
    for index, token in enumerate(tokens):
        if token in ("-X", "--request", "--method") and index + 1 < len(tokens):
            return tokens[index + 1].upper()
        for prefix in ("-X", "--request=", "--method="):
            if token.startswith(prefix) and len(token) > len(prefix):
                return token[len(prefix) :].upper()
    return None


def _sf(tokens: list[str]) -> str | None:  # noqa: C901 - one flat list of sf rules
    words: list[str] = []
    for token in tokens:
        if token.startswith("-"):
            break
        words.extend(part.lower() for part in token.split(":") if part)
    if words[:1] == ["force"]:
        words = words[1:]
    if not words:
        return None
    if words[0] == "api":
        method = _method(tokens)
        if "graphql" in words or (method is not None and method != "GET"):
            return "sf api request with a write method or GraphQL"
        return None
    if "password" in words:
        for word in ("generate", "set", "reset"):
            if word in words:
                return "sf " + " ".join(words[: words.index(word) + 1])
    for index, word in enumerate(words):
        if word == "deploy" and ("report" in words or "preview" in words):
            continue
        if word in SF_WRITE_WORDS:
            return "sf " + " ".join(words[: index + 1])
    return None


def _web(tool: str, tokens: list[str]) -> str | None:
    if not any(host in token.lower() for token in tokens for host in SALESFORCE_HOSTS):
        return None
    method = _method(tokens)
    flags = CURL_DATA_FLAGS if tool == "curl" else WGET_DATA_FLAGS
    sends = any(token in flags or token.startswith("--data") for token in tokens)
    if sends or (method is not None and method not in ("GET", "HEAD")):
        return f"{tool} sending data to a Salesforce host"
    return None


def _live_tests(args: list[str]) -> bool:
    if "--live" in args or "--run-live" in args:
        return True
    for index, arg in enumerate(args):
        expression = None
        if arg == "-m" and index + 1 < len(args) and args[index + 1] != "pytest":
            expression = args[index + 1]
        elif arg.startswith("-m") and len(arg) > 2 and not arg.startswith("-m="):
            expression = arg[2:]
        if expression is not None and LIVE_MARK.search(expression.lower()):
            return True
    return False


def _reasons(command: str, depth: int = 0) -> list[Reason]:  # noqa: C901 - one pass a segment
    found: list[Reason] = []
    if "sf-guard-approval" in command:
        found.append(("touches the approval file", True))
    if depth > 4:
        return found
    for inner in re.findall(r"\$\(([^()]*)\)", command):
        found += _reasons(inner, depth + 1)
    try:
        segments = _segments(command)
    except ValueError:
        if MENTIONS.search(command):
            found.append(("could not parse a command that mentions sf, pytest or curl", False))
        return found
    for tokens in segments:
        names = [_name(token) for token in tokens]
        if any(LIVE_VARIABLE.match(token) for token in tokens):
            found.append(("live tests switched on by a *LIVE* variable", False))
        if names[0] in SHELLS and "-c" in tokens[:-1]:
            found += _reasons(tokens[tokens.index("-c") + 1], depth + 1)
        if names[0] == "eval":
            found += _reasons(" ".join(tokens[1:]), depth + 1)
        for index, name in enumerate(names):
            if name in ("sf", "sfdx"):
                reason = _sf(tokens[index + 1 :])
                if reason:
                    found.append((reason, False))
                break
        for tool in ("curl", "wget"):
            if tool in names:
                reason = _web(tool, tokens)
                if reason:
                    found.append((reason, False))
        if ("pytest" in names or "py.test" in names) and _live_tests(tokens):
            found.append(("live tests (pytest live marker or flag)", False))
    return found


def verdict_for_command(command: str) -> str | None:
    """The first reason to block a shell command, or None if it may run."""
    reasons = _reasons(command)
    return reasons[0][0] if reasons else None


def _protected_path(path: str) -> bool:
    normal = path.replace("\\", "/")
    return normal.endswith("scripts/ain/sf_guard.py") or any(
        normal == name or normal.endswith("/" + name) for name in PROTECTED
    )


def _approved(project: Path, session: str) -> bool:
    try:
        lines = (project / APPROVAL).read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    wanted = f"session: {session}"
    return bool(session) and any(line.strip() == wanted for line in lines)


def _hook(payload: Any) -> tuple[int, str]:
    if not isinstance(payload, dict):
        return 2, "sf_guard: the hook input was not a JSON object; blocking to be safe."
    tool = str(payload.get("tool_name", ""))
    tool_input = payload.get("tool_input") or {}
    session = str(payload.get("session_id", ""))
    if not isinstance(tool_input, dict):
        tool_input = {}
    reasons: list[Reason] = []
    if tool == "Bash":
        reasons = _reasons(str(tool_input.get("command", "")))
    elif tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        path = str(tool_input.get("file_path") or tool_input.get("notebook_path") or "")
        if _protected_path(path):
            reasons = [("writes one of the guard's own files", True)]
    if not reasons:
        return 0, ""
    project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or Path.cwd())
    tamper = [reason for reason, guards in reasons if guards]
    if tamper:
        return 2, (
            f"sf_guard blocked this: {tamper[0]}. Only the person changes the guard's files "
            "(.claude/sf-guard-approval, .claude/settings*.json, scripts/ain/sf_guard.py)."
        )
    if _approved(project, session):
        return 0, ""
    return 2, (
        f"sf_guard blocked this: {reasons[0][0]}. It could change a Salesforce org or run live "
        "tests, so ask the person first.\n"
        "To allow Salesforce writes and live tests for this Claude Code session only, the "
        "person runs this in their own terminal, in the project folder:\n"
        f"  printf 'session: {session}\\n' > {APPROVAL}\n"
        "Deleting that file takes the approval back. AIN_SF_GUARD=off turns the guard off."
    )


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args[:1] == ["--check"] and len(args) == 2:
        reason = verdict_for_command(args[1])
        sys.stdout.write(f"blocked: {reason}\n" if reason else "allowed\n")
        return 2 if reason else 0
    if args:
        sys.stderr.write('usage: sf_guard.py [--check "COMMAND"]  (hook input on stdin)\n')
        return 2
    if os.environ.get("AIN_SF_GUARD", "").lower() == "off":
        return 0
    try:
        payload = json.loads(sys.stdin.read())
    except ValueError:
        sys.stderr.write("sf_guard: the hook input was not JSON; blocking to be safe.\n")
        return 2
    code, message = _hook(payload)
    if message:
        sys.stderr.write(message + "\n")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
