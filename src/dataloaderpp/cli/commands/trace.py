"""`dlpp trace` (INT-133): where every input row went, stage by stage.

``dlpp trace TABLE`` follows a workspace table back to its import; ``dlpp trace --job JOB``
follows the table a job loaded and, once the job has ended, adds the load stage from its
reconciliation (INT-040). Each stage shows rows in and out and the groups of rows that
left, with their reason, check or error code and field. Rows no record explains are
printed as unexplained.

Output holds IDs, counts, reason words, codes and field names, never a value.
"""

from __future__ import annotations

from typing import Annotated, Final

import typer

from dataloaderpp.application.jobs.reconcile import ENDED
from dataloaderpp.cli.commands._shared import ClientOpt, UnassignedOpt, WorkspaceOpt, loader
from dataloaderpp.cli.commands.jobs import bulk_inputs
from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.output import emit_result, plural, state_of, write_error
from dataloaderpp.core.drop_off import Drop, DropOffTrace, DropReason, Stage, StageStep

_STAGE: Final = {
    Stage.IMPORT: "Import",
    Stage.PREPARE: "Prepare",
    Stage.VALIDATE: "Validate",
    Stage.LOAD: "Load",
}
_REASON: Final = {
    DropReason.MALFORMED: "malformed lines skipped",
    DropReason.QUARANTINED: "set aside (quarantined)",
    DropReason.SKIPPED: "skipped (value not converted)",
    DropReason.FILTERED: "filtered out",
    DropReason.DEDUPLICATED: "duplicates removed",
    DropReason.BLOCKED: "blocked",
    DropReason.EXCLUDED: "excluded by hand",
    DropReason.FAILED: "failed",
    DropReason.ROLLED_BACK: "rolled back",
    DropReason.UNPROCESSED: "never processed",
    DropReason.UNKNOWN: "outcome unknown",
}


def _drop_line(drop: Drop) -> str:
    line = f"    {plural(drop.rows, 'row')} {_REASON[drop.reason]}"
    if drop.code is not None:
        line += f": {drop.code}"
    if drop.field is not None:
        line += f" on {drop.field}"
    if drop.artifact_ids:
        line += f" (kept in {', '.join(drop.artifact_ids)})"
    return line


def _stage_lines(stage: StageStep) -> list[str]:
    went_on = "committed" if stage.stage is Stage.LOAD else "out"
    lines = [f"  {_STAGE[stage.stage]}: {stage.rows_in} in, {stage.rows_out} {went_on}"]
    lines.extend(_drop_line(drop) for drop in sorted(stage.drops, key=lambda d: -d.rows))
    if stage.unexplained:
        lines.append(f"    {plural(stage.unexplained, 'row')} unexplained")
    return lines


def trace_lines(found: DropOffTrace) -> list[str]:
    """The trace in plain words, one stage after another."""
    head = f"Trace of table {found.table_artifact_id}"
    if found.job_id is not None:
        head += f" (job {found.job_id})"
    lines = [head]
    for stage in found.stages:
        lines.extend(_stage_lines(stage))
    if found.gaps:
        lines.append(f"  {plural(found.gaps, 'row')} changed between stages with no record")
    end = "every row is accounted for." if found.accounted else "some rows are unexplained."
    lines.append(f"  {found.rows_start} rows at the start, {found.rows_end} at the end; {end}")
    lines.extend(f"  Note: {note}" for note in found.notes)
    return lines


def trace(
    ctx: typer.Context,
    workspace_ref: WorkspaceOpt,
    table_ref: Annotated[
        str | None, typer.Argument(help="Table artifact ID; leave out with --job.")
    ] = None,
    job_id: Annotated[str | None, typer.Option("--job", help="Job ID to trace.")] = None,
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
) -> None:
    """Show where every input row went, stage by stage, for a table or a job."""
    if (table_ref is None) == (job_id is None):
        write_error(
            exit_code=ExitCode.USAGE,
            error="trace_target",
            message="Name a table, or a job with --job, but not both.",
            json_output=state_of(ctx).json_output,
        )
        raise typer.Exit(ExitCode.USAGE)
    with loader(ctx, workspace_ref, client_ref, unassigned) as (services, workspace, client):
        if job_id is not None:
            record = services.jobs.get(workspace.id, job_id, active_client=client)
            target, upload = (
                bulk_inputs(ctx, services, workspace, job_id, client)
                if record.last.state in ENDED
                else (None, None)
            )
            found = services.drop_off.for_job(
                workspace.id, job_id, target=target, upload=upload, active_client=client
            )
        elif table_ref is not None:
            found = services.drop_off.for_table(workspace.id, table_ref, active_client=client)
    emit_result(ctx, found.model_dump(mode="json"), text="\n".join(trace_lines(found)))
