"""Text and JSON output for `dlpp` (INT-008, CLI-07, Profile A).

stdout carries the result; stderr carries diagnostics. With ``--json`` each run prints
exactly one JSON document to stdout, built from the same values as the text output.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field

import typer

from dataloaderpp.core.redaction import Redactor


@dataclass(slots=True)
class CliState:
    """Global options shared by every command through the Typer context.

    ``environ`` is the environment ``main`` was given, so commands open the same data
    folder the tests point at.
    """

    json_output: bool = False
    environ: Mapping[str, str] = field(default_factory=lambda: os.environ)
    #: The run's redactor (INT-021), so a secret a command learns, such as an access
    #: token, is scrubbed from every later log line.
    redactor: Redactor | None = None


def state_of(ctx: typer.Context) -> CliState:
    """The global options for ``ctx``."""
    return _state(ctx)


def _state(ctx: typer.Context) -> CliState:
    state = ctx.find_root().obj
    return state if isinstance(state, CliState) else CliState()


def write_result(result: Mapping[str, object], *, text: str, json_output: bool) -> None:
    """Print a successful result."""
    if json_output:
        doc = {"ok": True, "exit_code": 0, "result": dict(result)}
        sys.stdout.write(json.dumps(doc, ensure_ascii=False) + "\n")
    else:
        sys.stdout.write(text + "\n")


def write_error(*, exit_code: int, error: str, message: str, json_output: bool) -> None:
    """Print an error: one JSON document on stdout, or one line on stderr."""
    if json_output:
        doc = {"ok": False, "exit_code": exit_code, "error": error, "message": message}
        sys.stdout.write(json.dumps(doc, ensure_ascii=False) + "\n")
    else:
        sys.stderr.write(f"Error: {message}\n")


def emit_result(ctx: typer.Context, result: Mapping[str, object], *, text: str) -> None:
    """Print a command's result in the format the global options chose."""
    write_result(result, text=text, json_output=_state(ctx).json_output)


def emit_findings(
    ctx: typer.Context,
    result: Mapping[str, object],
    *,
    text: str,
    message: str,
    exit_code: int = 1,
    error: str = "findings",
) -> None:
    """Print a result that found problems (exit 1, or 10 when they block): with ``--json``
    one document with ``ok`` false, the error, the message and the result; otherwise the
    text on stdout."""
    if _state(ctx).json_output:
        doc = {
            "ok": False,
            "exit_code": exit_code,
            "error": error,
            "message": message,
            "result": dict(result),
        }
        sys.stdout.write(json.dumps(doc, ensure_ascii=False) + "\n")
    else:
        sys.stdout.write(text + "\n")


def plural(count: int, noun: str) -> str:
    """``count`` and ``noun``, with an s unless the count is one: "1 row", "2 rows"."""
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"
