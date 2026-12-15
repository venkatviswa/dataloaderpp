"""`dlpp run` (INT-066, CLI-05, CLI-07, AC-32): send an approved plan.

The plan must be approved before anything connects: without an approval the command exits
14 and makes no request. No option approves. Then it signs in with the target's one
profile, checks the org and user against the binding, and rebuilds the plan request from
the binding the session holds now; the job service starts a job only when an approval
covers the plan and that request still matches it (a changed binding exits 14 too). One
approval sends a plan once: running it again exits 14 before connecting, until a person
approves it again. The job is sent once, by the API the plan froze, under its run lock.

Exit codes: 0 every row saved, 1 the job failed, 20 partial, 21 the outcome of some rows is
not known yet (reconcile the job). The terminal shows counts, IDs and codes, never values.
"""

from __future__ import annotations

from typing import Annotated, Final

import typer

from dataloaderpp.application.jobs import job_api_of
from dataloaderpp.bootstrap import connected_load
from dataloaderpp.cli.commands._shared import ClientOpt, UnassignedOpt, WorkspaceOpt, loader
from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.output import emit_findings, emit_result, state_of, write_error
from dataloaderpp.core.journal import ApprovalUsedError
from dataloaderpp.core.models import JobState
from dataloaderpp.core.plans import request_now

NOT_APPROVED_MESSAGE: Final = (
    "This plan is not approved, so nothing was sent. A person approves it with "
    "`dlpp plan approve` at a terminal, or in the app."
)
_EXIT_FOR_STATE: Final = {
    JobState.SUCCEEDED: ExitCode.SUCCESS,
    JobState.FAILED: ExitCode.FINDINGS,
    JobState.PARTIAL: ExitCode.PARTIAL,
    JobState.UNKNOWN: ExitCode.UNKNOWN_OUTCOME,
}
_ERROR_FOR_STATE: Final = {
    JobState.FAILED: "job_failed",
    JobState.PARTIAL: "partial",
    JobState.UNKNOWN: "unknown_outcome",
}


def run(
    ctx: typer.Context,
    plan_id: Annotated[str, typer.Argument(help="The approved plan to send.")],
    workspace_ref: WorkspaceOpt,
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
) -> None:
    """Send an approved plan's rows to Salesforce, once."""
    state = state_of(ctx)
    with loader(ctx, workspace_ref, client_ref, unassigned) as (loads, workspace, client):
        view = loads.plans.show(workspace.id, plan_id, active_client=client)
        if not view.approved:
            write_error(
                exit_code=ExitCode.APPROVAL_REQUIRED,
                error="approval_required",
                message=NOT_APPROVED_MESSAGE,
                json_output=state.json_output,
            )
            raise typer.Exit(ExitCode.APPROVAL_REQUIRED)
        plan = view.plan
        newest = [a for a in view.approvals if a.covers(plan)][-1]
        if loads.jobs.approval_used(workspace.id, newest.id, active_client=client):
            raise ApprovalUsedError
        api = job_api_of(plan)
        mapping = loads.sender.mapping_of(workspace.id, plan, active_client=client)
        with connected_load(
            state.environ, plan.target_environment_id, redactor=state.redactor
        ) as session:
            reads = session.reads
            current = request_now(
                plan,
                org_id=reads.identity.org_id,
                binding_id=reads.binding.id,
                profile_id=reads.binding.profile_id,
                api_version=reads.binding.api_version,
            )
            job = loads.jobs.start(workspace.id, plan.id, current, api, active_client=client)
            describe = reads.schema.describe(mapping.object)
            result = loads.sender.send(
                workspace.id,
                job.header.id,
                describe,
                session.writes,
                current=current,
                active_client=client,
            )
    document = {
        "plan_id": plan.id,
        "job_id": result.job.id,
        "state": result.job.state.value,
        "api": result.adapter.value,
        "rows": result.rows,
        "succeeded": result.succeeded,
        "failed": result.failed,
        "unprocessed": result.unprocessed,
        "unknown": result.unknown,
        "stopped_by": result.stopped_by,
    }
    code = _EXIT_FOR_STATE.get(result.job.state, ExitCode.UNKNOWN_OUTCOME)
    if code is ExitCode.SUCCESS:
        emit_result(ctx, document, text=result.line())
        return
    emit_findings(
        ctx,
        document,
        text=result.line(),
        message=result.line(),
        exit_code=code,
        error=_ERROR_FOR_STATE.get(result.job.state, "unknown_outcome"),
    )
    raise typer.Exit(code)
