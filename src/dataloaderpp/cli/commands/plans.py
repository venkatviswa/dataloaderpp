"""`dlpp plan` (INT-045, INT-066, CLI-05, CLI-07, AC-32): create, list, show and approve
frozen plans.

Approving is the one step that needs a person: the command shows the plan and its phrase
on stderr, reads what is typed at the terminal and records an approval with the terminal
method and the operating-system user name. Without a terminal on stdin and stderr it
refuses with exit 14 before asking and records nothing, so a script cannot approve by
piping the phrase. No option approves.

``create`` (INT-066) connects to the target, checks the org and user against its binding,
and runs the same checks as Quick Load (mapping, rows, API route and budget, Load Advisor).
It freezes the plan only when nothing blocks (exit 10 otherwise), against the binding the
session holds now. The mapping is a file (CLI-15), saved in the workspace as its next
version when it changed, so the plan's mapping hash always names a saved version. It never
approves.
"""

from __future__ import annotations

import getpass
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Final

import typer

from dataloaderpp.application.advisor import AdvisorService
from dataloaderpp.application.plans import PlanView
from dataloaderpp.application.quick_load import QuickLoadService
from dataloaderpp.application.validation import TargetChecks
from dataloaderpp.bootstrap import delete_job_data_on
from dataloaderpp.cli.commands import _shared
from dataloaderpp.cli.commands._shared import (
    ClientOpt,
    UnassignedOpt,
    WorkspaceOpt,
    connected,
    find_environment,
    loader,
    offline,
    read_limited,
)
from dataloaderpp.cli.commands.jobs import part_lines
from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.output import emit_findings, emit_result, plural, state_of, write_error
from dataloaderpp.core.load_settings import Adapter
from dataloaderpp.core.mapping import MAX_MAPPING_BYTES, parse_mapping
from dataloaderpp.core.models import ApprovalMethod, ExecutionPlan, Operation
from dataloaderpp.core.plans import ProductionNotAcknowledgedError
from dataloaderpp.core.quick_load import BoundOrg, QuickTarget
from dataloaderpp.core.registry import RegistryArchivedError

UNKNOWN_USER: Final = "terminal user"
NO_TERMINAL_MESSAGE: Final = (
    "Approving a plan needs a person typing its phrase at a terminal; nothing was "
    "recorded. Run this command in a terminal, or approve the plan in the app."
)
#: INT-148: asked before the code when the target is production.
PRODUCTION_QUESTION: Final = "This is a production load. Type yes if you understand: "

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


@app.command("create")
def create(
    ctx: typer.Context,
    environment: Annotated[
        list[str],
        typer.Argument(
            help="Target environment ID, or the client, org family and environment names."
        ),
    ],
    workspace_ref: WorkspaceOpt,
    table_id: Annotated[str, typer.Option("--table", help="The table artifact to load.")],
    mapping_file: Annotated[
        Path,
        typer.Option(
            "--mapping",
            help="A mapping file; it is saved in the workspace as its next version if changed.",
        ),
    ],
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
    api: Annotated[
        Adapter | None,
        typer.Option("--api", help="Use this API instead of the recommended one."),
    ] = None,
    accept_unknown: Annotated[
        bool,
        typer.Option(
            "--accept-unknown",
            help="Plan the load even though the check left some results unknown. It never "
            "plans a blocked check, and approving is still a separate step.",
        ),
    ] = False,
) -> None:
    """Check a load against the target org and freeze its plan. Approving is a separate
    step a person takes (`dlpp plan approve`). Results the check leaves unknown need
    `--accept-unknown` (INT-069)."""
    with (
        offline(ctx, workspace_ref, client_ref, unassigned) as (services, workspace, client),
        loader(ctx, workspace.id, client_ref, unassigned) as (loads, _, _),
    ):
        leaf = find_environment(services.registry, environment)
        mapping = parse_mapping(read_limited(mapping_file, MAX_MAPPING_BYTES))
        saved = services.mappings.save(workspace.id, mapping, active_client=client)
        quick = QuickLoadService(
            services.registry,
            services.workspaces,
            services.imports,
            services.mappings,
            services.validation,
            loads.plans,
            loads.jobs,
            privacy=loads.release,
            delete_job_data=lambda: delete_job_data_on(state_of(ctx).environ),
            # The workbench route: a strict workspace may plan here, and the plan service's
            # strict release checks decide (INT-143); Quick Load itself still refuses.
            refuse_strict=False,
        )
        with connected(ctx, leaf) as reads:
            describe = reads.schema.describe(mapping.object)
            check = quick.check(
                workspace.id,
                table_id,
                saved.mapping_id,
                describe,
                reads.routing,
                AdvisorService(describes=reads.schema, limits=reads.limits),
                active_client=client,
                finder=TargetChecks(finder=reads.records, org_id=reads.identity.org_id),
                preferred=api,
                version=saved.version,
            )
            bound = BoundOrg(
                org_id=reads.identity.org_id,
                binding_id=reads.binding.id,
                profile_id=reads.binding.profile_id,
                api_version=reads.binding.api_version,
                verified_at=datetime.now(UTC),
            )
        if not check.ready:
            reasons = list(check.blocking_reasons)
            emit_findings(
                ctx,
                {"ready": False, "blocking": reasons},
                text="\n".join(
                    ["Nothing was planned. The check found what blocks this load:"]
                    + [f"  {reason}" for reason in reasons]
                ),
                message=f"The check found {plural(len(reasons), 'thing')} that block this load.",
                exit_code=ExitCode.VALIDATION_BLOCKED,
                error="validation_blocked",
            )
            raise typer.Exit(ExitCode.VALIDATION_BLOCKED)
        unknowns = list(check.unknowns)
        if unknowns and not accept_unknown:
            emit_findings(
                ctx,
                {"ready": True, "unknown": unknowns},
                text="\n".join(
                    ["Nothing was planned. The check left results unknown:"]
                    + [f"  {line}" for line in unknowns]
                    + ["To plan the load with them, run this again with --accept-unknown."]
                ),
                message=f"The check left {plural(len(unknowns), 'result')} unknown.",
                exit_code=ExitCode.VALIDATION_BLOCKED,
                error="unknown_not_accepted",
            )
            raise typer.Exit(ExitCode.VALIDATION_BLOCKED)
        target = QuickTarget(
            leaf.id, mapping.object, Operation(mapping.operation.value), mapping.external_id_field
        )
        request = quick.request(table_id, target, mapping, check, bound)
        view = quick.draft_plan(
            workspace.id, request, check, active_client=client, accept_unknown=accept_unknown
        )
    result = {
        **_view(view),
        "route": check.route.adapter.value,
        "unknown_accepted": unknowns,
        "warnings": list(check.warnings),
    }
    lines = [
        _text(view),
        f"  Route: {check.route.adapter.value} ({check.route.reason})",
        *(f"  Unknown, accepted: {line}" for line in unknowns),
        *(f"  Warning: {line}" for line in check.warnings),
        "To approve it, a person runs `dlpp plan approve` with this plan ID at a terminal.",
    ]
    emit_result(ctx, result, text="\n".join(lines))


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
        jobs = [
            (record, services.jobs.parts(workspace.id, record.header.id, active_client=client))
            for record in services.jobs.list(workspace.id, active_client=client)
            if record.header.plan_id == plan_id
        ]
    lines = [_text(view)]
    for record, parts in jobs:
        words = f" in {len(parts)} Bulk jobs" if parts else ""
        lines.append(f"  Job {record.header.id}: {record.job.state.value}{words}")
        lines.extend(f"  {line}" for line in part_lines(parts))
    document = _view(view) | {
        "jobs": [
            {
                "id": record.header.id,
                "state": record.job.state.value,
                "parts": [
                    {"part": p.header.part, "id": p.header.id, "state": p.job.state.value}
                    for p in parts
                ],
            }
            for record, parts in jobs
        ]
    }
    emit_result(ctx, document, text="\n".join(lines))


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
    """Approve a plan by typing its code at the terminal; a production target asks you to
    type yes first (INT-148). No option answers either question."""
    _refuse_without_terminal(ctx)
    with loader(ctx, workspace_ref, client_ref, unassigned) as (services, workspace, client):
        if not workspace.active:
            raise RegistryArchivedError("workspace")
        view = services.plans.show(workspace.id, plan_id, active_client=client)
        sys.stderr.write(_text(view) + "\n")
        production = services.plans.needs_acknowledgement(view.environment.id)
        if production:
            sys.stderr.write(PRODUCTION_QUESTION)
            sys.stderr.flush()
            if sys.stdin.readline().strip().lower() != "yes":
                raise ProductionNotAcknowledgedError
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
            production_acknowledged=production,
        )
    approvals = len([a for a in view.approvals if a.covers(view.plan)]) + 1
    emit_result(
        ctx,
        {"approval": approval.model_dump(mode="json"), "approved": True},
        text=f"Approved plan {plan_id} as {approval.approved_by}"
        f"{', production acknowledged' if approval.production_acknowledged else ''} "
        f"({plural(approvals, 'approval')} on this plan).",
    )
