"""`dlpp advise` (INT-041, CLI-04, ADV-08, ADV-11): offline advice for a load scenario.

The scenario file names the objects, operations and counts; the advice says the load
order, how to link parents, which API each object takes, what it costs and what could
not be checked offline. It reads no org, writes nothing to Salesforce and builds no plan.
Any blocked line exits 1. ``--out`` writes the advice to a file that must not exist yet.
"""

from __future__ import annotations

import json
import os
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer

from dataloaderpp.application.advisor import AdvisorService
from dataloaderpp.cli.commands._shared import read_limited
from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.output import emit_findings, emit_result, plural
from dataloaderpp.core.advisor import (
    MAX_SCENARIO_BYTES,
    Advice,
    AdviceTargetExistsError,
    LineState,
    parse_scenario,
    render_markdown,
    render_text,
)


class AdviceFormat(StrEnum):
    TEXT = "text"
    MARKDOWN = "markdown"
    JSON = "json"


def _render(advice: Advice, kind: AdviceFormat) -> str:
    if kind is AdviceFormat.MARKDOWN:
        return render_markdown(advice)
    if kind is AdviceFormat.JSON:
        return json.dumps(advice.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n"
    return render_text(advice)


def _write(text: str, out: Path) -> None:
    """Write ``text`` to ``out`` without ever replacing a file that is there."""
    if out.exists():
        raise AdviceTargetExistsError
    partial = out.with_name(f".{out.name}.partial")
    partial.write_text(text, encoding="utf-8")
    try:
        os.link(partial, out)
    except FileExistsError:
        raise AdviceTargetExistsError from None
    finally:
        partial.unlink(missing_ok=True)


def advise(
    ctx: typer.Context,
    file: Annotated[
        Path,
        typer.Argument(exists=True, dir_okay=False, readable=True, help="The scenario file."),
    ],
    output_format: Annotated[
        AdviceFormat, typer.Option("--format", help="How to print the advice.")
    ] = AdviceFormat.TEXT,
    out: Annotated[
        Path | None,
        typer.Option("--out", dir_okay=False, help="Write the advice to this new file."),
    ] = None,
) -> None:
    """Advise on a load scenario offline: order, parent links, API, cost, not checked."""
    scenario = parse_scenario(read_limited(file, MAX_SCENARIO_BYTES))
    advice = AdvisorService().advise(scenario)
    rendered = _render(advice, output_format)
    result: dict[str, object] = {
        "blocked": advice.blocked,
        "advice": advice.model_dump(mode="json"),
    }
    if out is not None:
        _write(rendered, out)
        result["out"] = str(out)
        text = f"Wrote the advice to {out}"
    else:
        text = rendered.rstrip("\n")
    if not advice.blocked:
        emit_result(ctx, result, text=text)
        return
    count = sum(1 for line in advice.lines if line.state is LineState.BLOCKED)
    emit_findings(
        ctx, result, text=text, message=f"The advice has {plural(count, 'blocked line')}."
    )
    raise typer.Exit(ExitCode.FINDINGS)
