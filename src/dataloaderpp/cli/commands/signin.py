"""`dlpp login` and `dlpp verify` (INT-021; CLI-14, CON-04, CON-08).

`dlpp login --method sf-cli` signs in through an existing Salesforce CLI sign-in, reads the
org and user back from Salesforce, and saves a connection profile. An environment's first
binding needs the org confirmed: typed back in a terminal, or given as ``--confirm-org``
when nobody can be asked. There is no option for a password or security token (CON-08).
`dlpp verify` signs in with a saved profile and checks the org and user again; a mismatch
exits 12 and changes nothing.
"""

from __future__ import annotations

import sys
from enum import StrEnum
from typing import Annotated

import typer

from dataloaderpp.application.environments import SignInOutcome
from dataloaderpp.bootstrap import signin_service
from dataloaderpp.cli.commands import _shared
from dataloaderpp.cli.commands._shared import find_environment, registry
from dataloaderpp.cli.output import emit_result, state_of
from dataloaderpp.core.bindings import (
    BindingNotConfirmedError,
    Confirm,
    OrgIdentity,
    SignInMethodNotBuiltError,
    canonical_org_id,
)

_PROFILE_PREFIX = "profile_"


class Method(StrEnum):
    SF_CLI = "sf-cli"
    BROWSER = "browser"


def _same_org(answer: str, org_id: str) -> bool:
    try:
        return canonical_org_id(answer.strip()) == org_id
    except ValueError:
        return False


def _confirmer(ctx: typer.Context, confirm_org: str | None) -> Confirm:
    """Confirms a first binding: by ``--confirm-org``, or typed back in a terminal."""
    state = state_of(ctx)

    def confirm(found: OrgIdentity) -> bool:
        if confirm_org is not None:
            if _same_org(confirm_org, found.org_id):
                return True
            msg = (
                f"The sign-in reached {found.verified_type.value} org {found.org_id}, not the "
                "org given with --confirm-org, so nothing was changed."
            )
            raise BindingNotConfirmedError(msg)
        if state.json_output or not _shared.is_terminal():
            msg = (
                f"The sign-in reached {found.verified_type.value} org {found.org_id}. Nobody "
                "can confirm it here, so nothing was changed. Run again with --confirm-org "
                f"{found.org_id} if this is the right org."
            )
            raise BindingNotConfirmedError(msg)
        sys.stderr.write(
            f"The sign-in reached {found.verified_type.value} org {found.org_id} "
            f"({found.organization_type}).\n"
            "This environment is not bound to an org yet. Type the org ID to bind it: "
        )
        sys.stderr.flush()
        return _same_org(sys.stdin.readline(), found.org_id)

    return confirm


def _result(ctx: typer.Context, outcome: SignInOutcome, head: str) -> None:
    binding = (
        f"bound to org {outcome.org_id} (binding {outcome.binding_version})"
        if outcome.new_binding
        else f"org {outcome.org_id} matches binding {outcome.binding_version}"
    )
    emit_result(
        ctx,
        {
            "profile_id": outcome.profile_id,
            "environment_id": outcome.environment_id,
            "org_id": outcome.org_id,
            "verified_type": outcome.verified_type.value,
            "new_binding": outcome.new_binding,
            "binding_version": outcome.binding_version,
        },
        text=f"{head}: {outcome.verified_type.value} org, {binding}. Profile {outcome.profile_id}.",
    )


def login(
    ctx: typer.Context,
    environment: Annotated[
        list[str],
        typer.Argument(help="Environment ID, or the client, org family and environment names."),
    ],
    method: Annotated[
        Method,
        typer.Option(
            "--method",
            help="sf-cli uses a sign-in the Salesforce CLI already has; browser sign-in "
            "arrives in a later version.",
        ),
    ],
    alias: Annotated[
        str | None,
        typer.Option("--alias", help="The sf alias or username to use (sf-cli only)."),
    ] = None,
    name: Annotated[
        str | None,
        typer.Option("--name", help="The connection profile's name. Default: Salesforce CLI."),
    ] = None,
    confirm_org: Annotated[
        str | None,
        typer.Option(
            "--confirm-org",
            help="The org ID you expect, to confirm a first binding when nobody can type it.",
        ),
    ] = None,
) -> None:
    """Sign in, verify the org and user, and save a connection profile."""
    if method is Method.BROWSER:
        msg = "Browser sign-in arrives in a later version; use --method sf-cli for now."
        raise SignInMethodNotBuiltError(msg)
    if alias is None:
        raise typer.BadParameter("--method sf-cli needs --alias, the sf alias or username.")
    state = state_of(ctx)
    with registry(ctx) as service:
        leaf = find_environment(service, environment)
    with signin_service(state.environ, redactor=state.redactor) as signin:
        outcome = signin.login_sf_cli(
            leaf.id, alias, display_name=name, confirm=_confirmer(ctx, confirm_org)
        )
    _result(ctx, outcome, "Signed in")


def verify(
    ctx: typer.Context,
    target: Annotated[
        list[str],
        typer.Argument(
            help="A connection profile ID, an environment ID, or the client, org family and "
            "environment names."
        ),
    ],
    confirm_org: Annotated[
        str | None,
        typer.Option(
            "--confirm-org",
            help="The org ID you expect, to confirm a first binding when nobody can type it.",
        ),
    ] = None,
) -> None:
    """Sign in with a saved profile and check the org and user again."""
    state = state_of(ctx)
    with signin_service(state.environ, redactor=state.redactor) as signin:
        if len(target) == 1 and target[0].startswith(_PROFILE_PREFIX):
            profile_id = target[0]
        else:
            with registry(ctx) as service:
                leaf = find_environment(service, target)
            profile_id = signin.profile_for(leaf.id)
        outcome = signin.verify(profile_id, confirm=_confirmer(ctx, confirm_org))
    _result(ctx, outcome, "Verified")
