"""`dlpp client` (INT-047, CLI-11, ENV-01, ENV-10): create, list, show, rename, archive."""

from __future__ import annotations

from typing import Annotated

import typer

from dataloaderpp.cli.commands._shared import confirm_archive, find_client, registry
from dataloaderpp.cli.output import emit_result
from dataloaderpp.core.registry import Client

app = typer.Typer(help="Clients: the top of the registry.", no_args_is_help=True)

ClientArg = Annotated[str, typer.Argument(help="Client ID, or the exact name of an active client.")]


def _line(client: Client) -> str:
    marker = "" if client.active else "  (archived)"
    return f"{client.id}  {client.display_name}{marker}"


def _one(client: Client) -> dict[str, object]:
    return {"client": client.model_dump(mode="json")}


@app.command("create")
def create(ctx: typer.Context, name: Annotated[str, typer.Argument(help="Display name.")]) -> None:
    """Add a client."""
    with registry(ctx) as service:
        client = service.create_client(name)
    emit_result(ctx, _one(client), text=f"Created client {client.display_name} ({client.id})")


@app.command("list")
def list_clients(
    ctx: typer.Context,
    include_archived: Annotated[
        bool, typer.Option("--all", help="Include archived clients.")
    ] = False,
    search: Annotated[
        str | None, typer.Option("--search", help="Only names containing this text.")
    ] = None,
) -> None:
    """List clients by name."""
    with registry(ctx) as service:
        if search is None:
            clients = service.list_clients(include_archived=include_archived)
        else:
            clients = service.search_clients(search, include_archived=include_archived)
    text = "\n".join(_line(c) for c in clients) if clients else "No clients."
    emit_result(ctx, {"clients": [c.model_dump(mode="json") for c in clients]}, text=text)


@app.command("show")
def show(ctx: typer.Context, client_ref: ClientArg) -> None:
    """Show one client."""
    with registry(ctx) as service:
        client = find_client(service, client_ref)
    emit_result(ctx, _one(client), text=_line(client))


@app.command("rename")
def rename(
    ctx: typer.Context,
    client_ref: ClientArg,
    name: Annotated[str, typer.Argument(help="New display name.")],
) -> None:
    """Rename a client."""
    with registry(ctx) as service:
        client = service.rename_client(find_client(service, client_ref).id, name)
    emit_result(ctx, _one(client), text=f"Renamed client to {client.display_name}")


@app.command("archive")
def archive(
    ctx: typer.Context,
    client_ref: ClientArg,
    yes: Annotated[bool, typer.Option("--yes", help="Archive without asking.")] = False,
) -> None:
    """Archive a client. Its families, environments and workspaces stay as they are."""
    with registry(ctx) as service:
        client = find_client(service, client_ref)
        confirm_archive(ctx, kind="client", name=client.display_name, yes=yes)
        archived = service.archive_client(client.id)
    emit_result(ctx, _one(archived), text=f"Archived client {archived.display_name}")
