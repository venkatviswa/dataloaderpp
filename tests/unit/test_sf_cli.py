"""INT-021: the `sf` CLI as a subprocess with fixed arguments (CON-08, CON-10)."""

import subprocess

import pytest

from dataloaderpp.connectors.salesforce.auth.sf_cli import (
    SF_VERSION_FLOOR,
    SfCli,
    SfCliTokens,
)
from dataloaderpp.core.redaction import Redactor
from dataloaderpp.core.signin import (
    ConnectedAppBlockedError,
    SfCliFailedError,
    SfCliNoSignInError,
    SfCliNotFoundError,
    SfCliSignInExpiredError,
    SfCliVersionError,
)
from tests.unit._signin_fakes import (
    ACCESS_TOKEN,
    FRESH_TOKEN,
    INSTANCE_URL,
    ORG_ID,
    SF_PATH,
    USERNAME,
    FakeSfCli,
    sf_error,
    sf_ok,
)

TARGET = "synthetic-dev"


def _cli(fake: FakeSfCli, environ: dict[str, str] | None = None) -> SfCli:
    return SfCli(
        runner=fake,
        which=lambda name: SF_PATH if name == "sf" else None,
        environ=environ or {"PATH": "/usr/bin", "HOME": "/home/synthetic"},
    )


def test_display_and_token_use_fixed_arguments() -> None:
    fake = FakeSfCli()
    cli = _cli(fake)
    display = cli.display(TARGET)
    token = cli.access_token(TARGET)
    assert display.org_id == ORG_ID
    assert display.instance_url == INSTANCE_URL
    assert display.username == USERNAME
    assert token == ACCESS_TOKEN
    assert fake.calls == [
        [SF_PATH, "org", "display", "--target-org", TARGET, "--json"],
        [SF_PATH, "org", "auth", "show-access-token", "--target-org", TARGET, "--json"],
    ]
    for kwargs in fake.kwargs:
        assert kwargs.get("shell", False) is False
        assert kwargs["stdin"] is subprocess.DEVNULL
        assert kwargs["timeout"] > 0


def test_environment_is_scrubbed() -> None:
    fake = FakeSfCli()
    environ = {"PATH": "/usr/bin", "SF_TEMP_SHOW_SECRETS": "true", "HOME": "/home/synthetic"}
    _cli(fake, environ).display(TARGET)
    [env] = fake.envs
    assert "SF_TEMP_SHOW_SECRETS" not in env
    assert env["SF_DISABLE_TELEMETRY"] == "true"
    assert env["PATH"] == "/usr/bin"


def test_token_warning_is_not_a_failure_and_token_is_not_in_arguments() -> None:
    fake = FakeSfCli()
    cli = _cli(fake)
    assert cli.access_token(TARGET) == ACCESS_TOKEN
    assert all(ACCESS_TOKEN not in " ".join(call) for call in fake.calls)


@pytest.mark.parametrize(
    ("version", "ok"),
    [
        ("@salesforce/cli/2.160.6 darwin-arm64 node-v22.11.0", True),
        ("@salesforce/cli/2.136.8 linux-x64 node-v20", True),
        ("@salesforce/cli/2.136.7 linux-x64 node-v20", False),
        ("@salesforce/cli/1.99.0 win32-x64 node-v18", False),
    ],
)
def test_version_floor(version: str, ok: bool) -> None:
    cli = _cli(FakeSfCli(version=version))
    if ok:
        assert cli.check_version() >= SF_VERSION_FLOOR
    else:
        with pytest.raises(SfCliVersionError, match=r"2\.136\.8"):
            cli.check_version()


def test_unreadable_version_is_refused() -> None:
    with pytest.raises(SfCliVersionError):
        _cli(FakeSfCli(version="sfdx-cli/7.0.0")).check_version()


def test_missing_sf() -> None:
    cli = SfCli(runner=FakeSfCli(), which=lambda name: None, environ={})
    with pytest.raises(SfCliNotFoundError, match="Salesforce CLI"):
        cli.display(TARGET)


def test_timeout() -> None:
    with pytest.raises(SfCliFailedError, match="did not answer"):
        _cli(FakeSfCli(timeout=True)).display(TARGET)


def test_target_starting_with_a_dash_never_reaches_sf() -> None:
    fake = FakeSfCli()
    with pytest.raises(ValueError, match="alias or username"):
        _cli(fake).display("--target-dev-hub")
    assert fake.calls == []


@pytest.mark.parametrize(
    ("name", "message", "error"),
    [
        (
            "NamedOrgNotFoundError",
            "No authorization information found for synthetic-dev.",
            SfCliNoSignInError,
        ),
        ("NoAuthInfoFound", "No authorization information found.", SfCliNoSignInError),
        (
            "RefreshTokenAuthError",
            "Error authenticating with the refresh token due to: expired access/refresh token",
            SfCliSignInExpiredError,
        ),
        (
            "AuthError",
            "OAUTH_APP_BLOCKED: this app is blocked by admin; uninstalled connected app",
            ConnectedAppBlockedError,
        ),
        (
            "AuthError",
            "Users need the Approve Uninstalled Connected Apps permission",
            ConnectedAppBlockedError,
        ),
        ("WeirdError", "Something synthetic.user@example.invalid broke", SfCliFailedError),
    ],
)
def test_refusals_map_to_plain_errors(name: str, message: str, error: type[Exception]) -> None:
    fake = FakeSfCli(display_error=sf_error(name, message))
    with pytest.raises(error) as caught:
        _cli(fake).display(TARGET)
    text = str(caught.value)
    assert USERNAME not in text
    assert "synthetic-dev." not in text


def test_blocked_app_message_names_the_admin_action_and_no_workaround() -> None:
    fake = FakeSfCli(token_error=sf_error("AuthError", "uninstalled connected app is blocked"))
    with pytest.raises(ConnectedAppBlockedError) as caught:
        _cli(fake).access_token(TARGET)
    message = caught.value.message
    assert "admin" in message
    assert "install" in message
    assert "client ID" not in message
    assert "consumer key" not in message.lower()


@pytest.mark.parametrize(
    "stdout",
    [
        "not json",
        sf_ok({"accessToken": ""}),
        sf_ok({"accessToken": "[REDACTED]"}),
        sf_ok({"accessToken": "has spaces in it which a token never has"}),
        sf_ok({}),
    ],
)
def test_bad_token_output_is_refused(stdout: str) -> None:
    class Odd(FakeSfCli):
        def __call__(self, args, **kwargs):  # type: ignore[no-untyped-def]
            done = super().__call__(args, **kwargs)
            if "show-access-token" in args:
                return subprocess.CompletedProcess(list(args), 0, stdout, "")
            return done

    with pytest.raises(SfCliFailedError):
        _cli(Odd()).access_token(TARGET)


def test_bad_display_output_is_refused() -> None:
    fake = FakeSfCli(display=sf_ok({"id": "001000000000062", "instanceUrl": INSTANCE_URL}))
    with pytest.raises(SfCliFailedError):
        _cli(fake).display(TARGET)


def test_tokens_stay_in_memory_and_refresh_from_the_cli() -> None:
    fake = FakeSfCli(tokens=[ACCESS_TOKEN, FRESH_TOKEN])
    redactor = Redactor()
    tokens = SfCliTokens(_cli(fake), TARGET, redactor=redactor)
    assert tokens.current() == ACCESS_TOKEN
    assert tokens.current() == ACCESS_TOKEN
    assert tokens.refresh() == FRESH_TOKEN
    assert tokens.current() == FRESH_TOKEN
    assert len(fake.calls) == 2
    assert ACCESS_TOKEN not in repr(tokens)
    assert redactor.scrub(f"x {ACCESS_TOKEN} y {FRESH_TOKEN}") == "x [REDACTED] y [REDACTED]"


def test_a_refresh_checks_the_alias_still_names_the_verified_org_and_user() -> None:
    """Review, Dec 22: between the start of a session and a 401, `sf org login` can point
    the alias at another org. The refresh reads the alias again and refuses a token for
    any org, user or instance but the one the session verified."""
    from dataloaderpp.core.signin import SalesforceReplyError
    from tests.unit._signin_fakes import _ok

    fake = FakeSfCli(tokens=[ACCESS_TOKEN, FRESH_TOKEN])
    cli = _cli(fake)
    tokens = SfCliTokens(cli, TARGET, expected=cli.display(TARGET))
    assert tokens.current() == ACCESS_TOKEN
    assert tokens.refresh() == FRESH_TOKEN
    fake.display = _ok({"id": "00D000000000099", "instanceUrl": INSTANCE_URL, "username": USERNAME})
    fake.calls.clear()
    with pytest.raises(SalesforceReplyError):
        tokens.refresh()
    assert [call[1:3] for call in fake.calls] == [["org", "display"]]
