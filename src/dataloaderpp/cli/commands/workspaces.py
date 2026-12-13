"""`dlpp workspace` (INT-047, CLI-13, ENV-09, STO-09): workspaces of one client, or of
Unassigned.

There is no remembered active client in 0.2.0, so every command names its scope with
``--client`` or ``--unassigned`` and sees that scope only.
"""

from __future__ import annotations

import sys
from typing import Annotated, Final

import typer

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.cli.commands._shared import (
    confirm_archive,
    find_client,
    find_workspace,
    workspaces,
)
from dataloaderpp.cli.output import emit_result, state_of
from dataloaderpp.core.workspace import Retention, Workspace, WorkspaceWarning

VISIBLE_WARNING: Final = (
    "Warning: you chose this folder, so its name and path are visible to the operating "
    "system, backups and other apps. DataLoader++ names its own folders by ID (STO-09)."
)

app = typer.Typer(help="Workspaces of a client, or of Unassigned.", no_args_is_help=True)

ClientOpt = Annotated[
    str | None, typer.Option("--client", help="Client ID, or the exact name of an active client.")
]
UnassignedOpt = Annotated[
    bool, typer.Option("--unassigned", help="Workspaces that belong to no client.")
]
WorkspaceArg = Annotated[
    str, typer.Argument(help="Workspace ID, or the exact name of an active workspace.")
]


def _scope(service: RegistryService, client_ref: str | None, unassigned: bool) -> str | None:
    if (client_ref is None) == (not unassigned):
        raise typer.BadParameter("Give exactly one of --client and --unassigned.")
    return None if client_ref is None else find_client(service, client_ref).id


def _line(workspace: Workspace) -> str:
    marks = [workspace.retention.value.replace("_", "-"), workspace.location.value]
    if not workspace.active:
        marks.append("archived")
    return f"{workspace.id}  {workspace.display_name}  [{', '.join(marks)}]"


def _one(workspace: Workspace) -> dict[str, object]:
    return {"workspace": workspace.model_dump(mode="json")}


@app.command("create")
def create(
    ctx: typer.Context,
    name: Annotated[str, typer.Argument(help="Display name.")],
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
    path: Annotated[
        str | None, typer.Option("--path", help="An empty or new folder of your choice.")
    ] = None,
    delete_on_close: Annotated[
        bool,
        typer.Option("--delete-on-close", help="Remove its data files each time it closes."),
    ] = False,
) -> None:
    """Create a workspace."""
    retention = Retention.DELETE_ON_CLOSE if delete_on_close else Retention.KEEP
    with workspaces(ctx) as (registry, service):
        client_id = _scope(registry, client_ref, unassigned)
        created = service.create(client_id, name, folder=path, retention=retention)
    warnings = [w.value for w in created.warnings]
    if (
        WorkspaceWarning.CUSTOM_LOCATION_VISIBLE in created.warnings
        and not state_of(ctx).json_output
    ):
        sys.stderr.write(VISIBLE_WARNING + "\n")
    emit_result(
        ctx,
        _one(created.workspace) | {"warnings": warnings},
        text=f"Created workspace {_line(created.workspace)}\n{created.workspace.folder}",
    )


@app.command("list")
def list_workspaces(
    ctx: typer.Context,
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
    include_archived: Annotated[
        bool, typer.Option("--all", help="Include archived workspaces.")
    ] = False,
) -> None:
    """List the workspaces of one scope."""
    with workspaces(ctx) as (registry, service):
        client_id = _scope(registry, client_ref, unassigned)
        found = service.list(client_id, include_archived=include_archived)
    text = "\n".join(_line(w) for w in found) if found else "No workspaces."
    emit_result(ctx, {"workspaces": [w.model_dump(mode="json") for w in found]}, text=text)


@app.command("show")
def show(
    ctx: typer.Context,
    workspace_ref: WorkspaceArg,
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
) -> None:
    """Show one workspace and its folder."""
    with workspaces(ctx) as (registry, service):
        client_id = _scope(registry, client_ref, unassigned)
        workspace = find_workspace(service, workspace_ref, client_id, include_archived=True)
    emit_result(ctx, _one(workspace), text=f"{_line(workspace)}\n{workspace.folder}")


@app.command("archive")
def archive(
    ctx: typer.Context,
    workspace_ref: WorkspaceArg,
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
    yes: Annotated[bool, typer.Option("--yes", help="Archive without asking.")] = False,
) -> None:
    """Archive a workspace. Its folder and files stay where they are."""
    with workspaces(ctx) as (registry, service):
        client_id = _scope(registry, client_ref, unassigned)
        workspace = find_workspace(service, workspace_ref, client_id)
        confirm_archive(ctx, kind="workspace", name=workspace.display_name, yes=yes)
        archived = service.archive(workspace.id, active_client=client_id)
    emit_result(ctx, _one(archived), text=f"Archived workspace {archived.display_name}")


@app.command("assign")
def assign(
    ctx: typer.Context,
    workspace_ref: Annotated[
        str, typer.Argument(help="ID or exact name of an Unassigned workspace.")
    ],
    client_ref: Annotated[
        str, typer.Option("--client", help="Client ID, or the exact name of an active client.")
    ],
) -> None:
    """Give an Unassigned workspace to a client. Assigned workspaces never move."""
    with workspaces(ctx) as (registry, service):
        client = find_client(registry, client_ref)
        workspace = find_workspace(service, workspace_ref, None)
        assigned = service.assign(workspace.id, client.id)
    emit_result(
        ctx,
        _one(assigned),
        text=f"Assigned workspace {assigned.display_name} to {client.display_name}\n"
        f"{assigned.folder}",
    )
