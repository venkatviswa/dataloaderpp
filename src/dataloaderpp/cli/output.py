"""Text and JSON output for `dlpp` (INT-008, CLI-07, Profile A).

stdout carries the result; stderr carries diagnostics. With ``--json`` each run prints
exactly one JSON document to stdout, built from the same values as the text output.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping
from dataclasses import dataclass

import typer


@dataclass(slots=True)
class CliState:
    """Global options shared by every command through the Typer context."""

    json_output: bool = False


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
