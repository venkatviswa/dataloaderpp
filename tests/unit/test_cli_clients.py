"""INT-047: `dlpp client` (CLI-11, CLI-01, ENV-01, ENV-10)."""

import io
import json
from pathlib import Path

import pytest

from dataloaderpp.bootstrap import registry_service
from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.main import main


@pytest.fixture
def env(tmp_path: Path) -> dict[str, str]:
    return {"DLPP_DATA_DIR": str(tmp_path)}


def _json(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    return json.loads(capsys.readouterr().out)


def _create(env: dict[str, str], name: str, capsys: pytest.CaptureFixture[str]) -> str:
    assert main(["--json", "client", "create", name], environ=env) == 0
    result = _json(capsys)["result"]
    assert isinstance(result, dict)
    return str(result["client"]["id"])  # type: ignore[index]


def test_create_text_and_parity(env: dict[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["client", "create", "Acme  Corp"], environ=env) == 0
    out = capsys.readouterr().out
    assert "Created client Acme Corp" in out
    with registry_service(env) as service:
        [client] = service.list_clients()
    assert client.display_name == "Acme Corp"
    assert client.id in out


def test_create_json_shape(env: dict[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--json", "client", "create", "Acme"], environ=env) == 0
    doc = _json(capsys)
    assert doc["ok"] is True
    client = doc["result"]["client"]  # type: ignore[index]
    assert client["display_name"] == "Acme"
    assert client["status"] == "active"
    assert str(client["id"]).startswith("client_")


def test_duplicate_name_refused(env: dict[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    _create(env, "Acme", capsys)
    assert main(["--json", "client", "create", "ACME"], environ=env) == ExitCode.REFUSED
    assert _json(capsys)["error"] == "registry_conflict"


def test_list_search_and_all(env: dict[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    _create(env, "Acme", capsys)
    _create(env, "Globex", capsys)
    old = _create(env, "Acme Old", capsys)
    assert main(["client", "archive", old, "--yes"], environ=env) == 0
    capsys.readouterr()
    assert main(["--json", "client", "list"], environ=env) == 0
    names = [c["display_name"] for c in _json(capsys)["result"]["clients"]]  # type: ignore[index]
    assert names == ["Acme", "Globex"]
    assert main(["--json", "client", "list", "--search", "acme", "--all"], environ=env) == 0
    names = [c["display_name"] for c in _json(capsys)["result"]["clients"]]  # type: ignore[index]
    assert names == ["Acme", "Acme Old"]
    assert main(["client", "list"], environ=env) == 0
    text = capsys.readouterr().out
    assert "Acme" in text
    assert "Globex" in text


def test_empty_list_text(env: dict[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["client", "list"], environ=env) == 0
    assert "No clients" in capsys.readouterr().out


def test_show_by_name_or_id(env: dict[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    client_id = _create(env, "Acme", capsys)
    for ref in ("acme", client_id):
        assert main(["--json", "client", "show", ref], environ=env) == 0
        assert _json(capsys)["result"]["client"]["id"] == client_id  # type: ignore[index]


def test_unknown_client(env: dict[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--json", "client", "show", "Nobody"], environ=env) == ExitCode.REFUSED
    doc = _json(capsys)
    assert doc["error"] == "registry_not_found"
    assert "Nobody" not in str(doc["message"])


def test_rename(env: dict[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    client_id = _create(env, "Acme", capsys)
    assert main(["client", "rename", "Acme", "Acme Holdings"], environ=env) == 0
    capsys.readouterr()
    with registry_service(env) as service:
        assert service.get_client(client_id).display_name == "Acme Holdings"


def test_archive_needs_yes_without_a_terminal(
    env: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    client_id = _create(env, "Acme", capsys)
    assert main(["--json", "client", "archive", "Acme"], environ=env) == ExitCode.REFUSED
    assert _json(capsys)["error"] == "cancelled"
    with registry_service(env) as service:
        assert service.get_client(client_id).active


def test_archive_typed_confirmation(
    env: dict[str, str], capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    client_id = _create(env, "Acme", capsys)
    monkeypatch.setattr("dataloaderpp.cli.commands._shared.is_terminal", lambda: True)
    monkeypatch.setattr("sys.stdin", io.StringIO("wrong\n"))
    assert main(["client", "archive", "Acme"], environ=env) == ExitCode.REFUSED
    assert "Cancelled" in capsys.readouterr().err
    monkeypatch.setattr("sys.stdin", io.StringIO(" acme \n"))
    assert main(["client", "archive", "Acme"], environ=env) == 0
    assert "Archived client Acme" in capsys.readouterr().out
    with registry_service(env) as service:
        assert not service.get_client(client_id).active


def test_archive_does_not_cascade(env: dict[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    _create(env, "Acme", capsys)
    assert main(["env", "create", "Acme", "Core", "UAT", "--type", "sandbox"], environ=env) == 0
    assert main(["client", "archive", "Acme", "--yes"], environ=env) == 0
    capsys.readouterr()
    with registry_service(env) as service:
        [client] = service.list_clients(include_archived=True)
        [family] = service.list_families(client.id)
        assert family.active
