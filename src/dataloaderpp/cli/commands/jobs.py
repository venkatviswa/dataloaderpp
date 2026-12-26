"""`dlpp job` (INT-045, CLI-07, §11.3, AC-12): list and show jobs, group an ended job's
errors, make a retry table and save its results as files (INT-130).

Errors and retry read the job's stored result files and give one outcome per planned
row (INT-040). A retry is a new restricted table of the rows certainly not in
Salesforce; nothing is sent, and loading it needs a new plan and a new approval. A Bulk
job's results are matched to rows through its upload, rebuilt from the plan with the schema
saved on this computer for the plan's target (INT-120), the same way the Jobs page does; a
load sent as parts (INT-119) is covered across every part from the plan's job.
Export writes the job's successes or failures to the file ``--out`` names; the file holds
record values, and the output says how many rows it holds, never a value.
Resume (INT-127, INT-132) settles a Bulk job a closed app or an ended terminal left
behind: one that never uploaded is marked with every row not sent, with no sign-in and no
request; one Salesforce has is watched to its end over the plan target's saved sign-in.
Nothing is ever sent again.
Output holds IDs, counts, row numbers, error codes and field names, never a value.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Final, NoReturn

import typer

from dataloaderpp.bootstrap import BulkUploads, JobRecovery, LoadServices
from dataloaderpp.cli.commands._shared import ClientOpt, UnassignedOpt, WorkspaceOpt, loader
from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.output import emit_findings, emit_result, plural, state_of, write_error
from dataloaderpp.core.advisor import job_hints
from dataloaderpp.core.bulk_ingest import IngestTarget, IngestUpload
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.journal import JobApi, JobDiagnosis, JobRecord
from dataloaderpp.core.models import JobState
from dataloaderpp.core.reconcile import ErrorGroup, RowOutcome, group_errors
from dataloaderpp.core.result_export import ResultFileKind, ResultFormat, result_format_for
from dataloaderpp.core.workspace import Workspace

NO_RESULTS_MESSAGE: Final = (
    "This Bulk job keeps no result files on this computer, so its rows can't be matched to "
    "what Salesforce answered; nothing was changed."
)

app = typer.Typer(help="Jobs: list, show, resume, errors, retry and export.", no_args_is_help=True)
#: `dlpp job resume`'s exit code by the state the job ended in, as `dlpp run` gives.
_RESUME_EXIT: Final = {
    JobState.SUCCEEDED: ExitCode.SUCCESS,
    JobState.FAILED: ExitCode.FINDINGS,
    JobState.PARTIAL: ExitCode.PARTIAL,
}
_RESUME_ERROR: Final = {JobState.FAILED: "job_failed", JobState.PARTIAL: "partial"}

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


def part_lines(parts: tuple[JobRecord, ...]) -> list[str]:
    """One line per part of a load sent as several Bulk jobs (INT-119)."""
    return [
        f"  Part {p.header.part} of {p.header.parts}: {p.header.id}  {p.job.state.value}  "
        f"{_counts(p)}"
        + (f"  (Salesforce job {p.job.remote_job_id})" if p.job.remote_job_id else "")
        for p in parts
    ]


#: What ``dlpp job show`` says in place of Salesforce's message, which can quote a value.
MESSAGE_LEFT: Final = (
    "Salesforce left a message about this job. It can quote record values, so it is not "
    "printed here: open the job on the app's Jobs page to read it."
)


def _seconds(ms: int) -> str:
    return f"{ms / 1000:.1f} s"


def diagnosis_lines(found: JobDiagnosis | None, indent: str = "  ") -> list[str]:
    """What Salesforce said about how a Bulk job ran (INT-124): numbers, plain-words hints
    and whether it left a message, never the message itself (CLI-08). A number Salesforce
    left out is left out here too."""
    if found is None:
        return []
    lines: list[str] = []
    if found.retries is not None:
        lines.append(f"{indent}Retries: {found.retries}")
    if found.total_processing_ms is not None:
        split = [
            f"{name} {_seconds(ms)}"
            for name, ms in (
                ("API", found.api_active_processing_ms),
                ("automation", found.apex_processing_ms),
            )
            if ms is not None
        ]
        detail = f" ({', '.join(split)})" if split else ""
        lines.append(f"{indent}Processing time: {_seconds(found.total_processing_ms)}{detail}")
    lines.extend(f"{indent}Hint: {hint.text}" for hint in job_hints(found))
    if found.message_artifact_id is not None:
        lines.append(f"{indent}{MESSAGE_LEFT}")
    return lines


def diagnosis_result(found: JobDiagnosis | None) -> dict[str, object] | None:
    """The diagnosis for ``--json``: numbers, fixed words, hints and whether a message was
    left, with no artifact ID or message (CLI-08)."""
    if found is None:
        return None
    numbers = found.model_dump(
        mode="json",
        include={
            "retries",
            "total_processing_ms",
            "api_active_processing_ms",
            "apex_processing_ms",
            "job_type",
            "concurrency_mode",
        },
    )
    hints = [{"id": hint.id, "text": hint.text} for hint in job_hints(found)]
    return numbers | {"has_message": found.message_artifact_id is not None, "hints": hints}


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
        counts = {
            r.header.id: len(services.jobs.parts(workspace.id, r.header.id, active_client=client))
            for r in records
        }
    lines = [
        f"{r.header.id}  {r.header.api.value}  {r.job.state.value}  {_counts(r)}"
        + (f"  in {counts[r.header.id]} parts" if counts[r.header.id] else "")
        for r in records
    ]
    text = "\n".join(lines) if lines else "No jobs in this workspace."
    jobs = [_summary(r) | {"parts": counts[r.header.id]} for r in records]
    emit_result(ctx, {"jobs": jobs}, text=text)


@app.command("show")
def show(
    ctx: typer.Context,
    job_id: JobArg,
    workspace_ref: WorkspaceOpt,
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
) -> None:
    """Show a job: its plan, state, counts, parts, steps and result files."""
    with loader(ctx, workspace_ref, client_ref, unassigned) as (services, workspace, client):
        record = services.jobs.get(workspace.id, job_id, active_client=client)
        parts = services.jobs.parts(workspace.id, job_id, active_client=client)
        diagnosis = services.jobs.diagnosis(workspace.id, job_id, active_client=client)
        part_diagnoses = {
            p.header.id: services.jobs.diagnosis(workspace.id, p.header.id, active_client=client)
            for p in parts
        }
    job = record.job
    header = record.header
    lines = [
        f"Job {job.id} ({header.api.value}) for plan {job.plan_id}",
        f"  State: {job.state.value}",
        f"  Rows: {_counts(record)}",
    ]
    if header.parent_id is not None:
        lines.append(f"  Part {header.part} of {header.parts} of job {header.parent_id}")
    if parts:
        lines.append(f"  Sent as {len(parts)} Bulk jobs, one after another:")
        for part, line in zip(parts, part_lines(parts), strict=True):
            lines.append(line)
            lines.extend(diagnosis_lines(part_diagnoses[part.header.id], indent="    "))
    elif job.remote_job_id:
        lines.append(f"  Salesforce job: {job.remote_job_id}")
    lines.extend(diagnosis_lines(diagnosis))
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
        "parts": [
            _summary(p)
            | {"part": p.header.part, "diagnosis": diagnosis_result(part_diagnoses[p.header.id])}
            for p in parts
        ],
        "diagnosis": diagnosis_result(diagnosis),
    }
    emit_result(ctx, result, text="\n".join(lines))


@app.command("resume")
def resume(
    ctx: typer.Context,
    job_id: JobArg,
    workspace_ref: WorkspaceOpt,
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
) -> None:
    """Settle a Bulk job left behind when the app or a terminal stopped. One that never
    uploaded is marked with every row not sent; one Salesforce has is watched to its end.
    Nothing is sent again."""
    recovery = JobRecovery(state_of(ctx).environ)
    with loader(ctx, workspace_ref, client_ref, unassigned) as (services, workspace, client):
        services.jobs.recover(workspace.id, active_client=client)
        header = services.jobs.get(workspace.id, job_id, active_client=client).header
        if header.api is not JobApi.BULK_INGEST:
            _refuse(
                ctx,
                "job_not_bulk",
                f"Job {job_id} went through REST Collections, which a resume can't settle: "
                "its rows' outcome comes from the org. Nothing was changed.",
            )
        if header.parent_id is not None:
            _refuse(
                ctx,
                "job_part",
                f"Job {job_id} is part {header.part} of {header.parts} of job "
                f"{header.parent_id}. Resume covers every part from that job: use "
                f"{header.parent_id}.",
            )
        unsent = recovery.unsent(workspace.id, active_client=client)
    if job_id in unsent:
        record = recovery.mark_not_sent(workspace.id, job_id, active_client=client)
        line = (
            f"Job {job_id} stopped before uploading any rows, so none reached Salesforce. "
            f"{plural(record.job.unprocessed, 'row')} marked not sent; `dlpp job retry` "
            "makes them a new table."
        )
        action = "marked_not_sent"
    else:
        record = recovery.keep_watching(workspace.id, job_id, active_client=client)
        line = f"Job {job_id} {record.job.state.value.lower()}: {_counts(record)}."
        action = "watched"
    state = record.job.state
    document = _summary(record) | {"action": action}
    code = _RESUME_EXIT.get(state, ExitCode.UNKNOWN_OUTCOME)
    if code is ExitCode.SUCCESS:
        emit_result(ctx, document, text=line)
        return
    emit_findings(
        ctx,
        document,
        text=line,
        message=line,
        exit_code=code,
        error=_RESUME_ERROR.get(state, "unknown_outcome"),
    )
    raise typer.Exit(code)


def bulk_inputs(
    ctx: typer.Context,
    services: LoadServices,
    workspace: Workspace,
    job_id: str,
    client: str | None,
) -> tuple[IngestTarget | None, IngestUpload | None]:
    """What reconciling a job needs beyond its journal (INT-120): nothing for a REST job;
    for a Bulk job, its target and upload rebuilt from its plan with the schema saved on
    this computer. A part, or a Bulk job that keeps no result files, is refused."""
    record = services.jobs.get(workspace.id, job_id, active_client=client)
    header = record.header
    if header.api is not JobApi.BULK_INGEST:
        return None, None
    if header.parent_id is not None:
        _refuse(
            ctx,
            "job_part",
            f"Job {job_id} is part {header.part} of {header.parts} of job {header.parent_id}. "
            f"Errors and retry cover every part from that job: use {header.parent_id}.",
        )
    parts = services.jobs.parts(workspace.id, job_id, active_client=client)
    started = [part for part in parts if part.job.state is not JobState.APPROVED] or [record]
    if not all(_kept(services, workspace, part, client) for part in started):
        _refuse(ctx, "results_missing", NO_RESULTS_MESSAGE)
    return BulkUploads(state_of(ctx).environ, services.sender).rebuild_bulk(
        workspace.id, job_id, active_client=client
    )


def _kept(
    services: LoadServices, workspace: Workspace, record: JobRecord, client: str | None
) -> bool:
    """Whether the job keeps its result files on this computer."""
    if not record.results:
        return False
    try:
        for result in record.results:
            services.workspaces.artifact_path(
                workspace.id, result.artifact_id, active_client=client
            )
    except DataLoaderError:
        return False
    return True


def _refuse(ctx: typer.Context, error: str, message: str) -> NoReturn:
    write_error(
        exit_code=ExitCode.REFUSED,
        error=error,
        message=message,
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
        target, upload = bulk_inputs(ctx, services, workspace, job_id, client)
        rec = services.reconciler.reconcile(
            workspace.id, job_id, target=target, upload=upload, active_client=client
        )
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
        target, upload = bulk_inputs(ctx, services, workspace, job_id, client)
        made = services.reconciler.create_retry(
            workspace.id,
            job_id,
            codes=frozenset(codes) if codes else None,
            target=target,
            upload=upload,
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


VALUES_NOTE: Final = "Record values are in the file only; none are printed."
_ONE: Final = {ResultFileKind.SUCCESSES: "success", ResultFileKind.FAILURES: "failure"}


@app.command("export")
def export(
    ctx: typer.Context,
    job_id: JobArg,
    workspace_ref: WorkspaceOpt,
    kind: Annotated[
        ResultFileKind,
        typer.Option("--kind", help="successes (row, Salesforce ID, created) or failures."),
    ],
    out: Annotated[
        Path, typer.Option("--out", dir_okay=False, help="The .csv or .xlsx file to write.")
    ],
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
    fmt: Annotated[
        ResultFormat | None,
        typer.Option("--format", help="csv or xlsx; by default the --out file's suffix."),
    ] = None,
    force: Annotated[
        bool, typer.Option("--force", "--overwrite", help="Replace the --out file if it exists.")
    ] = False,
) -> None:
    """Save an ended job's successes or failures as a CSV or Excel file."""
    chosen = fmt or result_format_for(out) or ResultFormat.CSV
    with loader(ctx, workspace_ref, client_ref, unassigned) as (services, workspace, client):
        services.exporter.check(workspace.id, job_id, active_client=client)
        target, upload = bulk_inputs(ctx, services, workspace, job_id, client)
        saved = services.exporter.save(
            workspace.id,
            job_id,
            kind,
            out,
            chosen,
            target=target,
            upload=upload,
            overwrite=force,
            active_client=client,
        )
    joined = f" ({saved.parts} parts joined)" if saved.parts > 1 else ""
    noun = kind.value if saved.rows != 1 else _ONE[kind]
    lines = [f"Saved {saved.rows:,} {noun} to {out.name}{joined}."]
    if saved.unknown:
        lines.append(
            f"{plural(saved.unknown, 'row')} with an unknown outcome are in neither file; "
            "see dlpp job errors."
        )
    lines.append(VALUES_NOTE)
    result = {
        "kind": kind.value,
        "format": chosen.value,
        "rows": saved.rows,
        "parts": saved.parts,
        "unknown": saved.unknown,
        "file": out.name,
    }
    emit_result(ctx, result, text="\n".join(lines))
