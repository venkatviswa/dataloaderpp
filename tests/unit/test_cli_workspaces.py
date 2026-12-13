"""INT-047: `dlpp workspace` (CLI-13, ENV-09, STO-09)."""

import json
from pathlib import Path

import pytest

from dataloaderpp.bootstrap import workspace_services
from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.main import main


@pytest.fixture
def env(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> dict[str, str]:
    environ = {"DLPP_DATA_DIR": str(tmp_path / "data")}
    for name in ("Acme", "Globex"):
        assert main(["client", "create", name], environ=environ) == 0
    capsys.readouterr()
    return environ


def _json(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    return json.loads(capsys.readouterr().out)


def _create(env: dict[str, str], capsys: pytest.CaptureFixture[str], *args: str) -> dict:  # type: ignore[type-arg]
    assert main(["--json", "workspace", "create", *args], environ=env) == 0
    return _json(capsys)["result"]  # type: ignore[return-value]


def test_create_for_a_client_and_unassigned(
    env: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    owned = _create(env, capsys, "Q4 cleanup", "--client", "Acme")
    assert owned["warnings"] == []
    workspace = owned["workspace"]
    assert workspace["location"] == "default"
    assert "Q4" not in workspace["folder"]
    loose = _create(env, capsys, "Scratch", "--unassigned", "--delete-on-close")
    assert loose["workspace"]["client_id"] is None
    assert loose["workspace"]["retention"] == "delete_on_close"
    assert "unassigned" in loose["workspace"]["folder"]


def test_scope_is_required_and_single(
    env: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["workspace", "create", "Q4"], environ=env) == ExitCode.USAGE
    argv = ["workspace", "create", "Q4", "--client", "Acme", "--unassigned"]
    assert main(argv, environ=env) == ExitCode.USAGE
    assert main(["workspace", "list"], environ=env) == ExitCode.USAGE


def test_path_prints_the_visibility_warning(
    env: dict[str, str], capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    chosen = tmp_path / "Acme exports"
    argv = ["workspace", "create", "Q4", "--client", "Acme", "--path", str(chosen)]
    assert main(argv, environ=env) == 0
    captured = capsys.readouterr()
    assert "visible" in captured.err
    assert (chosen / "state.sqlite").is_file()
    result = _create(env, capsys, "Q1", "--client", "Acme", "--path", str(tmp_path / "other"))
    assert result["warnings"] == ["custom_location_visible"]


def test_list_is_client_scoped(env: dict[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    _create(env, capsys, "Acme work", "--client", "Acme")
    _create(env, capsys, "Globex work", "--client", "Globex")
    _create(env, capsys, "Loose", "--unassigned")
    assert main(["--json", "workspace", "list", "--client", "Acme"], environ=env) == 0
    names = [w["display_name"] for w in _json(capsys)["result"]["workspaces"]]  # type: ignore[index]
    assert names == ["Acme work"]
    assert main(["workspace", "list", "--unassigned"], environ=env) == 0
    text = capsys.readouterr().out
    assert "Loose" in text
    assert "Acme" not in text
    assert "Globex" not in text


def test_show_and_archive_by_name(env: dict[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    created = _create(env, capsys, "Q4", "--client", "Acme")["workspace"]
    argv = ["--json", "workspace", "show", "q4", "--client", "Acme"]
    assert main(argv, environ=env) == 0
    assert _json(capsys)["result"]["workspace"]["id"] == created["id"]  # type: ignore[index]
    argv = ["--json", "workspace", "show", "Q4", "--client", "Globex"]
    assert main(argv, environ=env) == ExitCode.REFUSED
    capsys.readouterr()
    argv = ["--json", "workspace", "show", created["id"], "--client", "Globex"]
    assert main(argv, environ=env) == ExitCode.REFUSED
    assert _json(capsys)["error"] == "workspace_scope"
    argv = ["--json", "workspace", "archive", "Q4", "--client", "Acme"]
    assert main(argv, environ=env) == ExitCode.REFUSED
    assert _json(capsys)["error"] == "cancelled"
    assert main(["workspace", "archive", "Q4", "--client", "Acme", "--yes"], environ=env) == 0
    capsys.readouterr()
    assert Path(created["folder"]).is_dir()
    assert main(["--json", "workspace", "list", "--client", "Acme", "--all"], environ=env) == 0
    [item] = _json(capsys)["result"]["workspaces"]  # type: ignore[index]
    assert item["status"] == "archived"


def test_assign_moves_an_unassigned_workspace(
    env: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    loose = _create(env, capsys, "Loose", "--unassigned")["workspace"]
    assert main(["--json", "workspace", "assign", "Loose", "--client", "Globex"], environ=env) == 0
    moved = _json(capsys)["result"]["workspace"]  # type: ignore[index]
    assert moved["id"] == loose["id"]
    assert not Path(loose["folder"]).exists()
    with workspace_services(env) as (registry, workspaces):
        [globex] = registry.search_clients("globex")
        assert [w.id for w in workspaces.list(globex.id)] == [loose["id"]]
        assert workspaces.list(None) == []
    argv = ["--json", "workspace", "assign", loose["id"], "--client", "Acme"]
    assert main(argv, environ=env) == ExitCode.REFUSED
    assert _json(capsys)["error"] == "workspace_scope"
