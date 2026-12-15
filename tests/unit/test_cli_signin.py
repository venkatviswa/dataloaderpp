"""INT-021 and INT-022: `dlpp login --method sf-cli|pkce` and `dlpp verify` (CLI-14, CON-01,
CON-04, CON-08)."""

import io
import json
from pathlib import Path

import pytest

from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.main import main
from dataloaderpp.core.bindings import BrowserSettings
from dataloaderpp.core.signin import SignInRefusedError
from tests.unit._pkce_fakes import CONSUMER_KEY, REFRESH_TOKEN, FakePkceOpener, MemorySecrets
from tests.unit._signin_fakes import (
    ACCESS_TOKEN,
    ORG_15,
    ORG_ID,
    OTHER_ORG_ID,
    FakeOpener,
    identity,
)

TERMINAL = "dataloaderpp.cli.commands._shared.is_terminal"
OPENER = "dataloaderpp.bootstrap.default_session_opener"


@pytest.fixture
def opener(monkeypatch: pytest.MonkeyPatch) -> FakeOpener:
    fake = FakeOpener()
    monkeypatch.setattr(OPENER, lambda environ, redactor: fake)
    return fake


@pytest.fixture
def env(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> dict[str, str]:
    environ = {"DLPP_DATA_DIR": str(tmp_path)}
    assert main(["client", "create", "Acme"], environ=environ) == 0
    assert main(["env", "create", "Acme", "Core", "UAT", "--type", "sandbox"], environ=environ) == 0
    capsys.readouterr()
    return environ


LOGIN = ["login", "Acme", "Core", "UAT", "--method", "sf-cli", "--alias", "synthetic-dev"]


def _json(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    loaded: dict[str, object] = json.loads(capsys.readouterr().out)
    return loaded


def test_login_with_confirm_org_binds(
    env: dict[str, str], opener: FakeOpener, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--json", *LOGIN, "--confirm-org", ORG_ID], environ=env) == 0
    out = capsys.readouterr().out
    assert ACCESS_TOKEN not in out
    result = json.loads(out)["result"]
    assert result["org_id"] == ORG_ID
    assert result["verified_type"] == "sandbox"
    assert result["new_binding"] is True
    assert result["binding_version"] == 1
    assert opener.targets == ["synthetic-dev"]


def test_fifteen_character_confirmation_is_accepted(
    env: dict[str, str], opener: FakeOpener, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([*LOGIN, "--confirm-org", ORG_15], environ=env) == 0
    assert ORG_ID in capsys.readouterr().out


def test_no_terminal_and_no_confirm_org_refuses_and_shows_the_org(
    env: dict[str, str], opener: FakeOpener, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--json", *LOGIN], environ=env) == ExitCode.REFUSED
    error = _json(capsys)
    assert error["error"] == "binding_not_confirmed"
    assert ORG_ID in str(error["message"])
    assert "--confirm-org" in str(error["message"])
    assert main(["--json", "verify", "Acme", "Core", "UAT"], environ=env) == ExitCode.REFUSED
    assert "dlpp login" in str(_json(capsys)["message"])


def test_wrong_confirm_org_refuses(
    env: dict[str, str], opener: FakeOpener, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--json", *LOGIN, "--confirm-org", OTHER_ORG_ID], environ=env) == ExitCode.REFUSED
    error = _json(capsys)
    assert error["error"] == "binding_not_confirmed"
    assert ORG_ID in str(error["message"])


def test_typed_confirmation_in_a_terminal(
    env: dict[str, str],
    opener: FakeOpener,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(TERMINAL, lambda: True)
    monkeypatch.setattr("sys.stdin", io.StringIO(ORG_ID + "\n"))
    assert main(LOGIN, environ=env) == 0
    captured = capsys.readouterr()
    assert ORG_ID in captured.err
    assert "sandbox" in captured.err
    assert "Type the org ID" in captured.err


def test_wrong_typed_confirmation_cancels(
    env: dict[str, str],
    opener: FakeOpener,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(TERMINAL, lambda: True)
    monkeypatch.setattr("sys.stdin", io.StringIO("nope\n"))
    assert main(LOGIN, environ=env) == ExitCode.REFUSED


def test_verify_by_environment_and_by_profile(
    env: dict[str, str], opener: FakeOpener, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--json", *LOGIN, "--confirm-org", ORG_ID], environ=env) == 0
    profile_id = _json(capsys)["result"]["profile_id"]  # type: ignore[index]
    assert main(["--json", "verify", "Acme", "Core", "UAT"], environ=env) == 0
    assert _json(capsys)["result"]["new_binding"] is False  # type: ignore[index]
    assert main(["--json", "verify", str(profile_id)], environ=env) == 0
    assert _json(capsys)["result"]["profile_id"] == profile_id  # type: ignore[index]


def test_verify_mismatch_exits_12(
    env: dict[str, str], opener: FakeOpener, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([*LOGIN, "--confirm-org", ORG_ID], environ=env) == 0
    opener.found = identity(org_id=OTHER_ORG_ID)
    capsys.readouterr()
    assert main(["--json", "verify", "Acme", "Core", "UAT"], environ=env) == 12
    assert _json(capsys)["error"] == "org_binding_mismatch"


def test_verify_without_a_profile_refuses(
    env: dict[str, str], opener: FakeOpener, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--json", "verify", "Acme", "Core", "UAT"], environ=env) == ExitCode.REFUSED
    assert "dlpp login" in str(_json(capsys)["message"])


def test_no_password_or_token_option(
    env: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["login", "--help"], environ=env) == 0
    text = capsys.readouterr().out.lower()
    assert "password" not in text
    assert "security token" not in text
    assert "--method" in text
    assert "sf-cli" in text


# INT-022: --method pkce (CLI-14, CON-01, AC-36)

PKCE_OPENER = "dataloaderpp.bootstrap.default_pkce_opener"
PKCE_LOGIN = ["login", "Acme", "Core", "UAT", "--method", "pkce"]


class PkceSetup:
    def __init__(self) -> None:
        self.opener = FakePkceOpener()
        self.settings: list[BrowserSettings] = []
        self.secrets = MemorySecrets()


@pytest.fixture
def pkce(monkeypatch: pytest.MonkeyPatch, opener: FakeOpener) -> PkceSetup:
    setup = PkceSetup()

    def make(environ: object, redactor: object, browser: BrowserSettings) -> FakePkceOpener:
        setup.settings.append(browser)
        return setup.opener

    monkeypatch.setattr(PKCE_OPENER, make)
    monkeypatch.setattr("dataloaderpp.bootstrap.OsKeyringStore", lambda: setup.secrets)
    return setup


def test_pkce_login_binds_and_prints_the_url(
    env: dict[str, str], pkce: PkceSetup, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ["--json", *PKCE_LOGIN, "--consumer-key", CONSUMER_KEY, "--confirm-org", ORG_ID]
    assert main(argv, environ=env) == 0
    captured = capsys.readouterr()
    result = json.loads(captured.out)["result"]
    assert result["new_binding"] is True
    assert result["method"] == "pkce"
    assert "/services/oauth2/authorize" in captured.err
    for value in (REFRESH_TOKEN, CONSUMER_KEY):
        assert value not in captured.out
    assert REFRESH_TOKEN not in captured.err
    assert pkce.opener.sign_ins == [("https://test.salesforce.com", CONSUMER_KEY)]
    assert pkce.settings == [BrowserSettings()]
    assert list(pkce.secrets.values.values()) == [REFRESH_TOKEN]


def test_pkce_key_from_a_file_and_browser_options(
    env: dict[str, str], pkce: PkceSetup, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    key_file = tmp_path / "consumer-key.txt"
    key_file.write_text(f"  {CONSUMER_KEY}\n", encoding="utf-8")
    argv = [
        *PKCE_LOGIN,
        "--consumer-key-file",
        str(key_file),
        "--my-domain",
        "acme--uat.sandbox.my.salesforce.com",
        "--port",
        "1818",
        "--wait",
        "60",
        "--no-browser",
        "--name",
        "UAT app",
        "--confirm-org",
        ORG_ID,
    ]
    assert main(argv, environ=env) == 0
    assert pkce.opener.sign_ins == [("https://acme--uat.sandbox.my.salesforce.com", CONSUMER_KEY)]
    assert pkce.settings == [BrowserSettings(port=1818, wait=60.0, use_browser=False)]
    assert "UAT app" in capsys.readouterr().out


@pytest.mark.parametrize(
    "extra",
    [
        [],
        ["--consumer-key", CONSUMER_KEY, "--consumer-key-file", "x"],
        ["--consumer-key", CONSUMER_KEY, "--alias", "synthetic-dev"],
        ["--consumer-key", CONSUMER_KEY, "--port", "80"],
    ],
)
def test_pkce_option_mistakes_are_usage_errors(
    env: dict[str, str], pkce: PkceSetup, extra: list[str]
) -> None:
    assert main([*PKCE_LOGIN, *extra], environ=env) == ExitCode.USAGE
    assert pkce.opener.sign_ins == []


def test_sf_cli_login_refuses_pkce_options(env: dict[str, str], opener: FakeOpener) -> None:
    assert main([*LOGIN, "--consumer-key", CONSUMER_KEY], environ=env) == ExitCode.USAGE
    assert opener.targets == []


def test_pkce_verify_resumes(
    env: dict[str, str], pkce: PkceSetup, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ["--json", *PKCE_LOGIN, "--consumer-key", CONSUMER_KEY, "--confirm-org", ORG_ID]
    assert main(argv, environ=env) == 0
    capsys.readouterr()
    assert main(["--json", "verify", "Acme", "Core", "UAT"], environ=env) == 0
    assert _json(capsys)["result"]["new_binding"] is False  # type: ignore[index]
    assert pkce.opener.resumes == [("https://test.salesforce.com", CONSUMER_KEY, REFRESH_TOKEN)]


def test_pkce_refusal_is_reported(
    env: dict[str, str], pkce: PkceSetup, capsys: pytest.CaptureFixture[str]
) -> None:
    pkce.opener.error = SignInRefusedError("access_denied", "end-user denied")
    argv = ["--json", *PKCE_LOGIN, "--consumer-key", CONSUMER_KEY]
    assert main(argv, environ=env) == ExitCode.REFUSED
    error = _json(capsys)
    assert error["error"] == "signin_refused"
    assert "access_denied" in str(error["message"])


def test_paste_prompt_only_in_a_terminal(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from dataloaderpp.cli.commands.signin import TerminalPrompt

    monkeypatch.setattr(TERMINAL, lambda: False)
    quiet = TerminalPrompt(json_output=False)
    quiet.show("https://login.salesforce.com/services/oauth2/authorize?x=1", opened=False)
    assert quiet.ask_redirect() is None
    err = capsys.readouterr().err
    assert "https://login.salesforce.com/services/oauth2/authorize?x=1" in err
    assert "http" in err
    assert "127.0.0.1" in err
    monkeypatch.setattr(TERMINAL, lambda: True)
    monkeypatch.setattr("sys.stdin", io.StringIO("http://127.0.0.1:1717/callback?code=a\n"))
    asking = TerminalPrompt(json_output=False)
    assert asking.ask_redirect() == "http://127.0.0.1:1717/callback?code=a"
    assert "Paste" in capsys.readouterr().err
    assert TerminalPrompt(json_output=True).ask_redirect() is None


def test_reads_resume_a_pkce_profile(
    env: dict[str, str], pkce: PkceSetup, capsys: pytest.CaptureFixture[str]
) -> None:
    from dataloaderpp.bootstrap import connected_reads

    argv = ["--json", *PKCE_LOGIN, "--consumer-key", CONSUMER_KEY, "--confirm-org", ORG_ID]
    assert main(argv, environ=env) == 0
    environment_id = _json(capsys)["result"]["environment_id"]  # type: ignore[index]
    with connected_reads(env, str(environment_id)) as reads:
        assert reads.identity.org_id == ORG_ID
        assert reads.binding.auth_method.value == "eca_pkce"
    assert pkce.opener.resumes == [("https://test.salesforce.com", CONSUMER_KEY, REFRESH_TOKEN)]
