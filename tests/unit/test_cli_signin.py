"""INT-021: `dlpp login --method sf-cli` and `dlpp verify` (CLI-14, CON-04, CON-08)."""

import io
import json
from pathlib import Path

import pytest

from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.main import main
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
