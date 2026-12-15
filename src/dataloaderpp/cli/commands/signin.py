"""`dlpp login` and `dlpp verify` (INT-021, INT-022; CLI-14, CON-01, CON-04, CON-08).

`dlpp login --method sf-cli` signs in through an existing Salesforce CLI sign-in, reads the
org and user back from Salesforce, and saves a connection profile. `dlpp login --method
pkce` signs in in the browser with the client's External Client App (its consumer key from
``--consumer-key`` or ``--consumer-key-file``) and keeps the refresh token in the OS
keyring. The sign-in address goes to stderr, with how to fix it if the browser changes the
loopback address to https; if no redirect arrives, the person can paste the address the
browser ended on. An environment's first
binding needs the org confirmed: typed back in a terminal, or given as ``--confirm-org``
when nobody can be asked. There is no option for a password or security token (CON-08).
`dlpp verify` signs in with a saved profile and checks the org and user again; a mismatch
exits 12 and changes nothing.
"""

from __future__ import annotations

import sys
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Final

import typer

from dataloaderpp.application.environments import SignInOutcome
from dataloaderpp.bootstrap import signin_service
from dataloaderpp.cli.commands import _shared
from dataloaderpp.cli.commands._shared import find_environment, registry
from dataloaderpp.cli.output import emit_result, state_of
from dataloaderpp.core.bindings import (
    DEFAULT_LOOPBACK_PORT,
    DEFAULT_SIGN_IN_WAIT,
    BindingNotConfirmedError,
    BrowserSettings,
    Confirm,
    OrgIdentity,
    canonical_org_id,
)
from dataloaderpp.core.connections import SignInMethod

_PROFILE_PREFIX = "profile_"
_KEY_FILE_MAX: Final = 4096
_PORT_MIN: Final = 1024
_PORT_MAX: Final = 65535


class Method(StrEnum):
    SF_CLI = "sf-cli"
    PKCE = "pkce"


class TerminalPrompt:
    """``BrowserPrompt`` for the terminal: the address and the https hint go to stderr; the
    paste fallback is asked only when someone can type."""

    def __init__(self, *, json_output: bool) -> None:
        self._json = json_output

    def show(self, url: str, *, opened: bool) -> None:
        head = (
            "Opened the sign-in page in your browser. If it didn't open, go to:"
            if opened
            else "Open this address in your browser to sign in:"
        )
        sys.stderr.write(
            f"{head}\n  {url}\n"
            "After you sign in, the browser comes back to http://127.0.0.1. If it shows an "
            "https://127.0.0.1 address that won't load, change https to http in the address "
            "bar and press Enter.\n"
        )
        sys.stderr.flush()

    def ask_redirect(self) -> str | None:
        if self._json or not _shared.is_terminal():
            return None
        sys.stderr.write(
            "No sign-in came back yet. Paste the address the browser ended on, or press "
            "Enter if you fixed it in the browser: "
        )
        sys.stderr.flush()
        return sys.stdin.readline().strip()


def _consumer_key(key: str | None, key_file: Path | None) -> str:
    if (key is None) == (key_file is None):
        msg = "--method pkce needs exactly one of --consumer-key or --consumer-key-file."
        raise typer.BadParameter(msg)
    if key is not None:
        return key.strip()
    assert key_file is not None  # noqa: S101 - one of the two is set, checked above
    try:
        with key_file.open("rb") as handle:
            data = handle.read(_KEY_FILE_MAX + 1)
    except OSError:
        msg = "The consumer key file couldn't be read."
        raise typer.BadParameter(msg) from None
    if len(data) > _KEY_FILE_MAX:
        msg = "The consumer key file is larger than a consumer key."
        raise typer.BadParameter(msg)
    try:
        return data.decode("utf-8").strip()
    except UnicodeDecodeError:
        msg = "The consumer key file isn't plain text."
        raise typer.BadParameter(msg) from None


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
    method = Method.PKCE if outcome.method is SignInMethod.PKCE else Method.SF_CLI
    binding = (
        f"bound to org {outcome.org_id} (binding {outcome.binding_version})"
        if outcome.new_binding
        else f"org {outcome.org_id} matches binding {outcome.binding_version}"
    )
    emit_result(
        ctx,
        {
            "profile_id": outcome.profile_id,
            "profile_name": outcome.profile_name,
            "method": method.value,
            "environment_id": outcome.environment_id,
            "org_id": outcome.org_id,
            "verified_type": outcome.verified_type.value,
            "new_binding": outcome.new_binding,
            "binding_version": outcome.binding_version,
        },
        text=(
            f"{head}: {outcome.verified_type.value} org, {binding}. "
            f"Profile {outcome.profile_name} ({outcome.profile_id})."
        ),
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
            help="sf-cli uses a sign-in the Salesforce CLI already has; pkce signs in in "
            "the browser with the client's External Client App.",
        ),
    ],
    alias: Annotated[
        str | None,
        typer.Option("--alias", help="The sf alias or username to use (sf-cli only)."),
    ] = None,
    name: Annotated[
        str | None,
        typer.Option(
            "--name",
            help="The connection profile's name. Default: Salesforce CLI, or Browser sign-in.",
        ),
    ] = None,
    consumer_key: Annotated[
        str | None,
        typer.Option("--consumer-key", help="The External Client App's consumer key (pkce)."),
    ] = None,
    consumer_key_file: Annotated[
        Path | None,
        typer.Option(
            "--consumer-key-file",
            help="A file holding the External Client App's consumer key (pkce).",
        ),
    ] = None,
    my_domain: Annotated[
        str | None,
        typer.Option(
            "--my-domain",
            help="Sign in on the org's My Domain host, e.g. acme.my.salesforce.com (pkce).",
        ),
    ] = None,
    port: Annotated[
        int,
        typer.Option(
            "--port",
            help="The loopback port the External Client App's callback URL names (pkce).",
        ),
    ] = DEFAULT_LOOPBACK_PORT,
    wait: Annotated[
        float,
        typer.Option(
            "--wait",
            min=5.0,
            max=3600.0,
            help="Seconds to wait for the browser before asking for the address (pkce).",
        ),
    ] = DEFAULT_SIGN_IN_WAIT,
    no_browser: Annotated[
        bool,
        typer.Option("--no-browser", help="Print the sign-in address instead of opening it."),
    ] = False,
    confirm_org: Annotated[
        str | None,
        typer.Option(
            "--confirm-org",
            help="The org ID you expect, to confirm a first binding when nobody can type it.",
        ),
    ] = None,
) -> None:
    """Sign in, verify the org and user, and save a connection profile."""
    pkce_options = (
        consumer_key is not None
        or consumer_key_file is not None
        or my_domain is not None
        or port != DEFAULT_LOOPBACK_PORT
        or wait != DEFAULT_SIGN_IN_WAIT
        or no_browser
    )
    state = state_of(ctx)
    if method is Method.SF_CLI:
        if pkce_options:
            msg = "That option is for --method pkce; --method sf-cli takes --alias."
            raise typer.BadParameter(msg)
        if alias is None:
            raise typer.BadParameter("--method sf-cli needs --alias, the sf alias or username.")
        with registry(ctx) as service:
            leaf = find_environment(service, environment)
        with signin_service(state.environ, redactor=state.redactor) as signin:
            outcome = signin.login_sf_cli(
                leaf.id, alias, display_name=name, confirm=_confirmer(ctx, confirm_org)
            )
        _result(ctx, outcome, "Signed in")
        return
    if alias is not None:
        raise typer.BadParameter("--alias is for --method sf-cli.")
    if not _PORT_MIN <= port <= _PORT_MAX:
        msg = f"--port is a port from {_PORT_MIN} to {_PORT_MAX}."
        raise typer.BadParameter(msg)
    key = _consumer_key(consumer_key, consumer_key_file)
    browser = BrowserSettings(port=port, wait=wait, use_browser=not no_browser)
    with registry(ctx) as service:
        leaf = find_environment(service, environment)
    with signin_service(state.environ, redactor=state.redactor, browser=browser) as signin:
        outcome = signin.login_pkce(
            leaf.id,
            key,
            TerminalPrompt(json_output=state.json_output),
            confirm=_confirmer(ctx, confirm_org),
            display_name=name,
            my_domain=my_domain,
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
