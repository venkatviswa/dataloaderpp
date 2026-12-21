"""`dlpp advise` (INT-041, CLI-04, ADV-08, ADV-11): offline advice for a load scenario,
and `dlpp advise failures` (INT-131): a finished job's failures in groups.

The scenario file names the objects, operations and counts; the advice says the load
order, how to link parents, which API each object takes, what it costs and what could
not be checked offline. It reads no org, writes nothing to Salesforce and builds no plan.
Any blocked line exits 1. ``--out`` writes the advice to a file that must not exist yet.
``dlpp advise FILE`` still works: a first word that names no subcommand is the scenario.

``dlpp advise failures JOB`` groups an ended job's failed rows by error code and field,
with counts and a fix per group from the rule table. It prints codes, field names, counts
and rule IDs; JSON adds the input row numbers. Never a value or Salesforce's message.
"""

from __future__ import annotations

import json
import os
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any

import typer
from typer.core import TyperGroup

from dataloaderpp.application.advisor import AdvisorService
from dataloaderpp.cli.commands._shared import (
    ClientOpt,
    UnassignedOpt,
    WorkspaceOpt,
    loader,
    read_limited,
)
from dataloaderpp.cli.commands.jobs import JobArg, bulk_inputs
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
from dataloaderpp.core.failure_review import FailureGrouping, render_review_text, review_json


class _ScenarioFirst(TyperGroup):
    """``dlpp advise FILE`` keeps working beside ``dlpp advise failures JOB``: when the
    first word names no subcommand, it is the scenario file."""

    # ``ctx`` is typer's own click Context, which typer doesn't export by name.
    def parse_args(self, ctx: Any, args: list[str]) -> list[str]:
        if args and args[0] not in self.commands and args[0] not in ("--help", "-h"):
            args = ["scenario", *args]
        return super().parse_args(ctx, args)


app = typer.Typer(
    cls=_ScenarioFirst,
    help="Advise on a load scenario, or review a finished job's failures.",
    no_args_is_help=True,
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


@app.command("scenario")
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


class FailuresFormat(StrEnum):
    TEXT = "text"
    JSON = "json"


@app.command("failures")
def failures(
    ctx: typer.Context,
    job_id: JobArg,
    workspace_ref: WorkspaceOpt,
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
    output_format: Annotated[
        FailuresFormat, typer.Option("--format", help="How to print the review.")
    ] = FailuresFormat.TEXT,
    by_code: Annotated[
        bool, typer.Option("--by-code", help="Group by error code only, not by field.")
    ] = False,
) -> None:
    """Group a finished job's failed rows by error code and field, with a fix for each."""
    grouping = FailureGrouping.CODE if by_code else FailureGrouping.CODE_AND_FIELD
    with loader(ctx, workspace_ref, client_ref, unassigned) as (services, workspace, client):
        services.failures.check(workspace.id, job_id, active_client=client)
        target, upload = bulk_inputs(ctx, services, workspace, job_id, client)
        review = services.failures.review(
            workspace.id,
            job_id,
            grouping=grouping,
            target=target,
            upload=upload,
            active_client=client,
        )
    result = review_json(review)
    if output_format is FailuresFormat.JSON:
        text = json.dumps(result, indent=2, ensure_ascii=False)
    else:
        text = render_review_text(review).rstrip("\n")
    emit_result(ctx, result, text=text)
