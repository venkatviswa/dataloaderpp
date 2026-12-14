"""`dlpp plan` (INT-045, CLI-05, CLI-07, AC-32): list, show and approve frozen plans.

Approving is the one step that needs a person: the command shows the plan and its phrase
on stderr, reads what is typed at the terminal and records an approval with the terminal
method and the operating-system user name. Without a terminal on stdin and stderr it
refuses with exit 14 before asking and records nothing, so a script cannot approve by
piping the phrase. No option approves. Creating a plan needs the target org's ID,
binding and connection profile, so ``create`` comes with connecting (INT-023).
"""

from __future__ import annotations

import getpass
import sys
from typing import Annotated, Final

import typer

from dataloaderpp.application.plans import PlanView
from dataloaderpp.cli.commands import _shared
from dataloaderpp.cli.commands._shared import ClientOpt, UnassignedOpt, WorkspaceOpt, loader
from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.output import emit_result, plural, state_of, write_error
from dataloaderpp.core.models import ApprovalMethod, ExecutionPlan
from dataloaderpp.core.registry import RegistryArchivedError

UNKNOWN_USER: Final = "terminal user"
NO_TERMINAL_MESSAGE: Final = (
    "Approving a plan needs a person typing its phrase at a terminal; nothing was "
    "recorded. Run this command in a terminal, or approve the plan in the app."
)

app = typer.Typer(help="Frozen plans: list, show and approve.", no_args_is_help=True)

PlanArg = Annotated[str, typer.Argument(help="Plan ID.")]


def _approver() -> str:
    """The operating-system user name, or a stand-in when the system cannot say."""
    try:
        name = getpass.getuser().strip()
    except OSError, KeyError, ImportError:
        return UNKNOWN_USER
    return name[:200] if name else UNKNOWN_USER


def _plan_summary(plan: ExecutionPlan) -> dict[str, object]:
    return {
        "id": plan.id,
        "plan_hash": plan.plan_hash,
        "operation": plan.operation.value,
        "artifact_id": plan.artifact_id,
        "created_at": plan.created_at.isoformat(),
    }


def _view(view: PlanView) -> dict[str, object]:
    return {
        "plan": view.plan.model_dump(mode="json"),
        "environment": {
            "id": view.environment.id,
            "alias": view.environment.alias,
            "expected_type": view.environment.expected_type.value,
        },
        "approvals": [approval.model_dump(mode="json") for approval in view.approvals],
        "approved": view.approved,
        "phrase": view.phrase,
    }


def _text(view: PlanView) -> str:
    plan = view.plan
    lines = [
        f"Plan {plan.id}",
        f"  Hash: {plan.plan_hash}",
        f"  Operation: {plan.operation.value}",
        f"  Table: {plan.artifact_id} (sha256 {plan.artifact_sha256})",
        f"  Mapping: sha256 {plan.mapping_sha256}",
        f"  Target: {view.environment.alias} ({view.environment.expected_type.value}), "
        f"org {plan.target_org_id}",
        f"  API version: {plan.api_version}",
    ]
    lines.extend(f"  Setting {name}: {value}" for name, value in plan.settings)
    covering = [a for a in view.approvals if a.covers(plan)]
    if covering:
        lines.extend(
            f"  Approved by {a.approved_by} ({a.method.value}) at {a.approved_at.isoformat()}"
            for a in covering
        )
    else:
        lines.append(f"  Not approved. To approve, type: {view.phrase}")
    return "\n".join(lines)


@app.command("list")
def list_plans(
    ctx: typer.Context,
    workspace_ref: WorkspaceOpt,
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
) -> None:
    """List the workspace's plans and whether each is approved."""
    with loader(ctx, workspace_ref, client_ref, unassigned) as (services, workspace, client):
        rows: list[dict[str, object]] = []
        for plan in services.plans.list(workspace.id, active_client=client):
            view = services.plans.show(workspace.id, plan.id, active_client=client)
            rows.append(
                {
                    **_plan_summary(plan),
                    "target_environment": view.environment.alias,
                    "approved": view.approved,
                }
            )
    lines = [
        f"{row['id']}  {row['operation']}  {row['target_environment']}  "
        f"[{'approved' if row['approved'] else 'not approved'}]"
        for row in rows
    ]
    text = "\n".join(lines) if lines else "No plans in this workspace."
    emit_result(ctx, {"plans": rows}, text=text)


@app.command("show")
def show(
    ctx: typer.Context,
    plan_id: PlanArg,
    workspace_ref: WorkspaceOpt,
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
) -> None:
    """Show a frozen plan, its approvals and the phrase that approves it."""
    with loader(ctx, workspace_ref, client_ref, unassigned) as (services, workspace, client):
        view = services.plans.show(workspace.id, plan_id, active_client=client)
    emit_result(ctx, _view(view), text=_text(view))


def _refuse_without_terminal(ctx: typer.Context) -> None:
    if _shared.is_terminal():
        return
    write_error(
        exit_code=ExitCode.APPROVAL_REQUIRED,
        error="approval_required",
        message=NO_TERMINAL_MESSAGE,
        json_output=state_of(ctx).json_output,
    )
    raise typer.Exit(ExitCode.APPROVAL_REQUIRED)


@app.command("approve")
def approve(
    ctx: typer.Context,
    plan_id: PlanArg,
    workspace_ref: WorkspaceOpt,
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
) -> None:
    """Approve a plan by typing its phrase at the terminal. No option approves."""
    _refuse_without_terminal(ctx)
    with loader(ctx, workspace_ref, client_ref, unassigned) as (services, workspace, client):
        if not workspace.active:
            raise RegistryArchivedError("workspace")
        view = services.plans.show(workspace.id, plan_id, active_client=client)
        sys.stderr.write(_text(view) + "\n")
        sys.stderr.write(f"Type {view.phrase} to approve this plan: ")
        sys.stderr.flush()
        typed = sys.stdin.readline()
        approval = services.plans.approve(
            workspace.id,
            plan_id,
            typed=typed,
            approved_by=_approver(),
            method=ApprovalMethod.TERMINAL,
            active_client=client,
        )
    approvals = len([a for a in view.approvals if a.covers(view.plan)]) + 1
    emit_result(
        ctx,
        {"approval": approval.model_dump(mode="json"), "approved": True},
        text=f"Approved plan {plan_id} as {approval.approved_by} "
        f"({plural(approvals, 'approval')} on this plan).",
    )
