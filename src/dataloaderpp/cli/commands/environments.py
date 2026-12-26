"""`dlpp env` (INT-047, CLI-12, ENV-01, ENV-02, ENV-06, ENV-10): org families and their
environments under a client.

Connection state is always "not connected" until sign-in exists (INT-021), and no
verified org ID is known yet (INT-023). Nothing here reads or shows a secret.
"""

from __future__ import annotations

from typing import Annotated, Final

import typer

from dataloaderpp.cli.commands._shared import (
    confirm_archive,
    find_client,
    find_environment,
    find_family,
    registry,
    require_family,
)
from dataloaderpp.cli.output import emit_result
from dataloaderpp.core.registry import AccessPolicy, Environment, ExpectedType, OrgFamily

NOT_CONNECTED: Final = "not_connected"

app = typer.Typer(help="Org families and environments under a client.", no_args_is_help=True)

ClientArg = Annotated[str, typer.Argument(help="Client ID, or the exact name of an active client.")]
EnvRefs = Annotated[
    list[str],
    typer.Argument(help="Environment ID, or CLIENT FAMILY ALIAS.", show_default=False),
]


def _item(environment: Environment) -> dict[str, object]:
    return environment.model_dump(mode="json") | {
        "production": environment.expected_type is ExpectedType.PRODUCTION,
        "read_only": environment.access_policy is AccessPolicy.READ_ONLY,
        "connection_state": NOT_CONNECTED,
        "verified_org_id": None,
    }


def _line(environment: Environment) -> str:
    marks = [environment.expected_type.value]
    if environment.expected_type is ExpectedType.PRODUCTION:
        marks[0] = "PRODUCTION"
    marks.append(
        "read-only" if environment.access_policy is AccessPolicy.READ_ONLY else "read-write"
    )
    marks.append("not connected")
    if not environment.active:
        marks.append("archived")
    return f"{environment.alias}  [{', '.join(marks)}]  {environment.id}"


def _family_line(family: OrgFamily) -> str:
    marker = "" if family.active else "  (archived)"
    return f"{family.display_name}{marker}  {family.id}"


@app.command("create")
def create(
    ctx: typer.Context,
    client_ref: ClientArg,
    family_name: Annotated[str, typer.Argument(help="Org family; made if it does not exist.")],
    alias: Annotated[str, typer.Argument(help="Environment name, such as UAT.")],
    expected_type: Annotated[
        ExpectedType, typer.Option("--type", help="What kind of org this should be.")
    ],
    read_only: Annotated[
        bool | None,
        typer.Option(
            "--read-only/--read-write",
            help="Default: read-write. A read-only environment refuses every load.",
        ),
    ] = None,
) -> None:
    """Add an environment, making its org family on first use."""
    policy = None
    if read_only is not None:
        policy = AccessPolicy.READ_ONLY if read_only else AccessPolicy.READ_WRITE
    with registry(ctx) as service:
        client = find_client(service, client_ref)
        family = find_family(service, client, family_name)
        family_created = family is None
        if family is None:
            family = service.create_family(client.id, family_name)
        environment = service.create_environment(
            family.id, alias, expected_type, access_policy=policy
        )
    lines = []
    if family_created:
        lines.append(f"Created org family {family.display_name} ({family.id})")
    lines.append(f"Created environment {_line(environment)}")
    emit_result(
        ctx,
        {
            "family": family.model_dump(mode="json"),
            "family_created": family_created,
            "environment": _item(environment),
        },
        text="\n".join(lines),
    )


@app.command("list")
def list_environments(
    ctx: typer.Context,
    client_ref: ClientArg,
    include_archived: Annotated[
        bool, typer.Option("--all", help="Include archived families and environments.")
    ] = False,
) -> None:
    """List a client's org families and environments."""
    families: list[dict[str, object]] = []
    lines: list[str] = []
    with registry(ctx) as service:
        client = find_client(service, client_ref)
        for family in service.list_families(client.id, include_archived=include_archived):
            environments = service.list_environments(family.id, include_archived=include_archived)
            families.append(
                family.model_dump(mode="json") | {"environments": [_item(e) for e in environments]}
            )
            lines.append(_family_line(family))
            lines.extend(f"  {_line(e)}" for e in environments)
    text = "\n".join(lines) if lines else f"No org families for {client.display_name}."
    emit_result(ctx, {"client": client.model_dump(mode="json"), "families": families}, text=text)


@app.command("show")
def show(ctx: typer.Context, refs: EnvRefs) -> None:
    """Show one environment."""
    with registry(ctx) as service:
        environment = find_environment(service, refs)
    emit_result(ctx, {"environment": _item(environment)}, text=_line(environment))


@app.command("archive")
def archive(
    ctx: typer.Context,
    refs: EnvRefs,
    family_flag: Annotated[
        bool, typer.Option("--family", help="Archive the org family CLIENT FAMILY instead.")
    ] = False,
    yes: Annotated[bool, typer.Option("--yes", help="Archive without asking.")] = False,
) -> None:
    """Archive an environment, or with --family an org family. Nothing under it changes."""
    with registry(ctx) as service:
        if family_flag:
            if len(refs) != 2:
                raise typer.BadParameter("With --family, give the client and org family.")
            family = require_family(service, find_client(service, refs[0]), refs[1])
            confirm_archive(ctx, kind="org family", name=family.display_name, yes=yes)
            archived_family = service.archive_family(family.id)
            emit_result(
                ctx,
                {"family": archived_family.model_dump(mode="json")},
                text=f"Archived org family {archived_family.display_name}",
            )
            return
        environment = find_environment(service, refs)
        confirm_archive(ctx, kind="environment", name=environment.alias, yes=yes)
        archived = service.archive_environment(environment.id)
    emit_result(
        ctx, {"environment": _item(archived)}, text=f"Archived environment {archived.alias}"
    )
