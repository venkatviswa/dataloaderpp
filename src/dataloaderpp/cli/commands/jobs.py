"""`dlpp job` (INT-045, CLI-07, §11.3, AC-12): list and show jobs, group an ended job's
errors and make a retry table.

Errors and retry read the job's stored result files and give one outcome per planned
row (INT-040). A retry is a new restricted table of the rows certainly not in
Salesforce; nothing is sent, and loading it needs a new plan and a new approval. A Bulk
job's results are matched to rows through its upload, which is rebuilt from the plan with
the connected schema, so both commands refuse a Bulk job until connecting lands (INT-023).
Output holds IDs, counts, row numbers, error codes and field names, never a value.
"""

from __future__ import annotations

from typing import Annotated, Final

import typer

from dataloaderpp.bootstrap import LoadServices
from dataloaderpp.cli.commands._shared import ClientOpt, UnassignedOpt, WorkspaceOpt, loader
from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.output import emit_result, plural, state_of, write_error
from dataloaderpp.core.journal import JobApi, JobRecord
from dataloaderpp.core.reconcile import ErrorGroup, RowOutcome, group_errors
from dataloaderpp.core.workspace import Workspace

BULK_MESSAGE: Final = (
    "Errors and retry for a Bulk job need its upload rebuilt from the connected schema, "
    "which comes with connecting to the org; nothing was changed."
)

app = typer.Typer(help="Jobs: list, show, errors and retry.", no_args_is_help=True)

JobArg = Annotated[str, typer.Argument(help="Job ID.")]


def _summary(record: JobRecord) -> dict[str, object]:
    job = record.job
    return {
        "id": job.id,
        "plan_id": job.plan_id,
        "api": record.header.api.value,
        "state": job.state.value,
        "expected": record.header.expected,
        "succeeded": job.succeeded,
        "failed": job.failed,
        "unprocessed": job.unprocessed,
        "updated_at": job.updated_at.isoformat(),
    }


def _counts(record: JobRecord) -> str:
    job = record.job
    return (
        f"{job.succeeded} succeeded, {job.failed} failed, {job.unprocessed} unprocessed "
        f"of {record.header.expected}"
    )


@app.command("list")
def list_jobs(
    ctx: typer.Context,
    workspace_ref: WorkspaceOpt,
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
) -> None:
    """List the workspace's jobs with their state and counts."""
    with loader(ctx, workspace_ref, client_ref, unassigned) as (services, workspace, client):
        records = services.jobs.list(workspace.id, active_client=client)
    lines = [
        f"{r.header.id}  {r.header.api.value}  {r.job.state.value}  {_counts(r)}" for r in records
    ]
    text = "\n".join(lines) if lines else "No jobs in this workspace."
    emit_result(ctx, {"jobs": [_summary(r) for r in records]}, text=text)


@app.command("show")
def show(
    ctx: typer.Context,
    job_id: JobArg,
    workspace_ref: WorkspaceOpt,
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
) -> None:
    """Show a job: its plan, state, counts, steps and result files."""
    with loader(ctx, workspace_ref, client_ref, unassigned) as (services, workspace, client):
        record = services.jobs.get(workspace.id, job_id, active_client=client)
    job = record.job
    lines = [
        f"Job {job.id} ({record.header.api.value}) for plan {job.plan_id}",
        f"  State: {job.state.value}",
        f"  Rows: {_counts(record)}",
    ]
    if job.remote_job_id:
        lines.append(f"  Salesforce job: {job.remote_job_id}")
    lines.extend(
        f"  Step {e.seq}: {e.state.value} ({e.reason.value}) at {e.at.isoformat()}"
        for e in record.events
    )
    lines.extend(
        f"  Result {r.kind.value}: {r.artifact_id} ({plural(r.rows, 'row')})"
        for r in record.results
    )
    result = {
        "header": record.header.model_dump(mode="json"),
        "job": job.model_dump(mode="json"),
        "events": [e.model_dump(mode="json") for e in record.events],
        "results": [r.model_dump(mode="json") for r in record.results],
    }
    emit_result(ctx, result, text="\n".join(lines))


def _collections_only(
    ctx: typer.Context,
    services: LoadServices,
    workspace: Workspace,
    job_id: str,
    client: str | None,
) -> None:
    """Refuse a Bulk job: its rows cannot be matched without the connected schema."""
    record = services.jobs.get(workspace.id, job_id, active_client=client)
    if record.header.api is not JobApi.BULK_INGEST:
        return
    write_error(
        exit_code=ExitCode.REFUSED,
        error="connection_needed",
        message=BULK_MESSAGE,
        json_output=state_of(ctx).json_output,
    )
    raise typer.Exit(ExitCode.REFUSED)


def _group_line(group: ErrorGroup) -> str:
    field = group.field or "(no field)"
    code = group.code or "(no code)"
    rows = ", ".join(str(row) for row in group.first_rows)
    more = "" if group.rows <= len(group.first_rows) else ", ..."
    return f"  {field}  {code}  {plural(group.rows, 'row')} (rows {rows}{more})"


@app.command("errors")
def errors(
    ctx: typer.Context,
    job_id: JobArg,
    workspace_ref: WorkspaceOpt,
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
) -> None:
    """Group an ended job's failed and rolled-back rows by field and error code."""
    with loader(ctx, workspace_ref, client_ref, unassigned) as (services, workspace, client):
        _collections_only(ctx, services, workspace, job_id, client)
        rec = services.reconciler.reconcile(workspace.id, job_id, active_client=client)
    groups = group_errors(rec)
    outcomes = {outcome.value: rec.count(outcome) for outcome in RowOutcome}
    summary = ", ".join(f"{count} {name.replace('_', ' ')}" for name, count in outcomes.items())
    lines = [f"Job {job_id}: {summary}"]
    lines.extend(_group_line(group) for group in groups)
    if not groups:
        lines.append("  No errors.")
    result = {
        "outcomes": outcomes,
        "ambiguous": rec.ambiguous,
        "unmatched": rec.unmatched,
        "groups": [group.model_dump(mode="json") for group in groups],
    }
    emit_result(ctx, result, text="\n".join(lines))


@app.command("retry")
def retry(
    ctx: typer.Context,
    job_id: JobArg,
    workspace_ref: WorkspaceOpt,
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
    codes: Annotated[
        list[str] | None,
        typer.Option(
            "--code", help="Retry only failed rows with this error code; repeat for more."
        ),
    ] = None,
) -> None:
    """Make a new table of the rows certainly not in Salesforce. Nothing is sent."""
    with loader(ctx, workspace_ref, client_ref, unassigned) as (services, workspace, client):
        _collections_only(ctx, services, workspace, job_id, client)
        made = services.reconciler.create_retry(
            workspace.id,
            job_id,
            codes=frozenset(codes) if codes else None,
            active_client=client,
        )
    selection = made.selection
    held = [{"row": row, "reason": reason.value} for row, reason in selection.held]
    result = {
        "artifact_id": made.table.id,
        "rows": made.table.row_count,
        "retried": list(selection.rows),
        "held": held,
        "codes": sorted(codes) if codes else None,
    }
    text = (
        f"Made retry table {made.table.id} with {plural(made.table.row_count, 'row')}; "
        f"{plural(len(held), 'row')} held back. Loading it needs a new plan and a new "
        "approval."
    )
    emit_result(ctx, result, text=text)
