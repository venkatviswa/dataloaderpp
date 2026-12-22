"""Helpers the command groups share (INT-047): opening services, finding a record by ID
or name, and typed confirmation.

The data commands (INT-050) name a workspace and its scope the same way as `dlpp
workspace`: ``--workspace`` with exactly one of ``--client`` and ``--unassigned``.

A record on the command line is its ID or the exact name of an active one, compared by the
registry's name key. An unknown name refuses with the registry's own not-found error, which
names the kind of record and never the name typed.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Final

import polars as pl
import typer

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.transforms import is_table
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.bootstrap import (
    ConnectedReads,
    LoadServices,
    OfflineServices,
    connected_reads,
    load_services,
    offline_services,
    registry_service,
    workspace_services,
)
from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.output import state_of, write_error
from dataloaderpp.core.registry import (
    Client,
    Environment,
    OrgFamily,
    RegistryNotFoundError,
    name_key,
)
from dataloaderpp.core.transforms import is_reserved_name
from dataloaderpp.core.workspace import (
    ArtifactNotFoundError,
    Workspace,
    WorkspaceNotFoundError,
    check_environment_scope,
)

_CLIENT_PREFIX: Final = "client_"
_FAMILY_PREFIX: Final = "family_"
_ENV_PREFIX: Final = "env_"
_WORKSPACE_PREFIX: Final = "ws_"

ClientOpt = Annotated[
    str | None, typer.Option("--client", help="Client ID, or the exact name of an active client.")
]
UnassignedOpt = Annotated[
    bool, typer.Option("--unassigned", help="Workspaces that belong to no client.")
]
WorkspaceOpt = Annotated[
    str,
    typer.Option("--workspace", help="Workspace ID, or the exact name of an active workspace."),
]


@contextmanager
def registry(ctx: typer.Context) -> Iterator[RegistryService]:
    """The registry service over the data folder ``main`` was given."""
    with registry_service(state_of(ctx).environ) as service:
        yield service


@contextmanager
def workspaces(ctx: typer.Context) -> Iterator[tuple[RegistryService, WorkspaceService]]:
    """The registry and workspace services over the data folder ``main`` was given."""
    with workspace_services(state_of(ctx).environ) as services:
        yield services


def _is_id(ref: str, prefix: str) -> bool:
    rest = ref.removeprefix(prefix)
    return rest != ref and len(rest) == 32 and all(c in "0123456789abcdef" for c in rest)


def find_client(service: RegistryService, ref: str) -> Client:
    """The client with ID ``ref``, or the active client named ``ref``."""
    if _is_id(ref, _CLIENT_PREFIX):
        return service.get_client(ref)
    key = name_key(ref)
    for client in service.list_clients():
        if name_key(client.display_name) == key:
            return client
    raise RegistryNotFoundError("client")


def find_family(service: RegistryService, client: Client, ref: str) -> OrgFamily | None:
    """The client's family with ID ``ref``, or its active family named ``ref``; None when
    no family has that name."""
    if _is_id(ref, _FAMILY_PREFIX):
        family = service.get_family(ref)
        if family.client_id != client.id:
            raise RegistryNotFoundError("org family")
        return family
    key = name_key(ref)
    for family in service.list_families(client.id):
        if name_key(family.display_name) == key:
            return family
    return None


def require_family(service: RegistryService, client: Client, ref: str) -> OrgFamily:
    """Like ``find_family``, but an unknown family refuses."""
    family = find_family(service, client, ref)
    if family is None:
        raise RegistryNotFoundError("org family")
    return family


def find_environment(service: RegistryService, refs: list[str]) -> Environment:
    """An environment by its ID, or by CLIENT FAMILY ALIAS of an active one."""
    if len(refs) == 1 and _is_id(refs[0], _ENV_PREFIX):
        return service.get_environment(refs[0])
    if len(refs) != 3:
        raise typer.BadParameter(
            "Give an environment ID, or the client, org family and environment names."
        )
    client = find_client(service, refs[0])
    family = require_family(service, client, refs[1])
    key = name_key(refs[2])
    for environment in service.list_environments(family.id):
        if name_key(environment.alias) == key:
            return environment
    raise RegistryNotFoundError("environment")


def check_connected_scope(
    service: RegistryService, workspace: Workspace, environment: Environment
) -> str:
    """The client ``environment`` belongs to. Refuses, before any sign-in, to read its org
    into ``workspace`` unless that is the workspace's client too; an Unassigned workspace
    is assigned first (ENV-09)."""
    family = service.get_family(environment.org_family_id)
    check_environment_scope(workspace.client_id, family.client_id)
    return family.client_id


def find_workspace(
    service: WorkspaceService, ref: str, client_id: str | None, *, include_archived: bool = False
) -> Workspace:
    """The workspace with ID ``ref`` in this scope, or its active workspace named ``ref``.
    A workspace of another scope is refused as if it did not exist (ENV-09)."""
    if _is_id(ref, _WORKSPACE_PREFIX):
        return service.get(ref, active_client=client_id)
    key = name_key(ref)
    for workspace in service.list(client_id, include_archived=include_archived):
        if workspace.active and name_key(workspace.display_name) == key:
            return workspace
    raise WorkspaceNotFoundError


def scope_of(service: RegistryService, client_ref: str | None, unassigned: bool) -> str | None:
    """The client ID that ``--client`` names, or None for ``--unassigned``; exactly one of
    the two must be given."""
    if (client_ref is None) == (not unassigned):
        raise typer.BadParameter("Give exactly one of --client and --unassigned.")
    return None if client_ref is None else find_client(service, client_ref).id


@contextmanager
def offline(
    ctx: typer.Context, workspace_ref: str, client_ref: str | None, unassigned: bool
) -> Iterator[tuple[OfflineServices, Workspace, str | None]]:
    """Every offline service, the workspace the options name and its client ID."""
    with offline_services(state_of(ctx).environ) as services:
        client_id = scope_of(services.registry, client_ref, unassigned)
        workspace = find_workspace(services.workspaces, workspace_ref, client_id)
        yield services, workspace, client_id


@contextmanager
def loader(
    ctx: typer.Context, workspace_ref: str, client_ref: str | None, unassigned: bool
) -> Iterator[tuple[LoadServices, Workspace, str | None]]:
    """The plan, job and reconcile services, the workspace the options name and its
    client ID (INT-045). Archived workspaces are found by ID so they can still be read."""
    with load_services(state_of(ctx).environ) as services:
        client_id = scope_of(services.registry, client_ref, unassigned)
        workspace = find_workspace(services.workspaces, workspace_ref, client_id)
        yield services, workspace, client_id


@contextmanager
def connected(ctx: typer.Context, environment: Environment) -> Iterator[ConnectedReads]:
    """Read services over a verified session to ``environment`` (INT-032). The org and
    user are checked against its binding before anything is read."""
    state = state_of(ctx)
    with connected_reads(state.environ, environment.id, redactor=state.redactor) as reads:
        yield reads


def table_file(
    services: OfflineServices, workspace: Workspace, table_ref: str, client_id: str | None
) -> Path | None:
    """The read-only Parquet file of a workspace table, or None when the artifact is not a
    table. An unknown artifact refuses."""
    for artifact in services.workspaces.list_artifacts(workspace.id, active_client=client_id):
        if artifact.id == table_ref:
            if not is_table(artifact.step_version):
                return None
            return services.workspaces.artifact_path(
                workspace.id, artifact.id, active_client=client_id
            )
    raise ArtifactNotFoundError


def data_columns(table: Path) -> list[str]:
    """A table's column names in order, without DataLoader++'s own columns."""
    return [name for name in pl.read_parquet_schema(table) if not is_reserved_name(name)]


def read_limited(path: Path, limit: int) -> bytes:
    """At most ``limit`` + 1 bytes of ``path``, so a file over the limit is refused by its
    reader without being read whole."""
    with path.open("rb") as handle:
        return handle.read(limit + 1)


def is_terminal() -> bool:
    """True when someone can answer a prompt. Tests replace this."""
    return sys.stdin.isatty() and sys.stderr.isatty()


def confirm_archive(ctx: typer.Context, *, kind: str, name: str, yes: bool) -> None:
    """Ask the user to type ``name`` back before archiving, unless ``--yes`` was given.

    With ``--json`` or no terminal there is nobody to ask, so ``--yes`` is required and
    the command refuses with exit 3 and ``cancelled``. A wrong answer cancels too.
    """
    if yes:
        return
    state = state_of(ctx)
    if state.json_output or not is_terminal():
        write_error(
            exit_code=ExitCode.REFUSED,
            error="cancelled",
            message=f"Archiving a {kind} needs --yes when nobody can confirm it here; "
            "nothing was changed.",
            json_output=state.json_output,
        )
        raise typer.Exit(ExitCode.REFUSED)
    sys.stderr.write(f"Type the {kind} name to archive it: ")
    sys.stderr.flush()
    answer = sys.stdin.readline()
    if not answer.strip() or name_key(answer) != name_key(name):
        raise typer.Abort
