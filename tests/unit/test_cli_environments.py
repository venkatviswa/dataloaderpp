"""INT-047: `dlpp env` (CLI-12, ENV-01, ENV-02, ENV-06, ENV-10)."""

import json
from pathlib import Path

import pytest

from dataloaderpp.bootstrap import registry_service
from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.main import main
from dataloaderpp.core.registry import AccessPolicy
from tests.security._planted import REGISTERED_SECRETS


@pytest.fixture
def env(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> dict[str, str]:
    environ = {"DLPP_DATA_DIR": str(tmp_path)}
    assert main(["client", "create", "Acme"], environ=environ) == 0
    capsys.readouterr()
    return environ


def _json(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    return json.loads(capsys.readouterr().out)


def test_create_makes_the_family_on_first_use(
    env: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ["--json", "env", "create", "Acme", "Core CRM", "Prod", "--type", "production"]
    assert main(argv, environ=env) == 0
    result = _json(capsys)["result"]
    assert result["family_created"] is True  # type: ignore[index]
    environment = result["environment"]  # type: ignore[index]
    assert environment["alias"] == "Prod"
    assert environment["access_policy"] == "read_write"  # INT-148: production loads now
    argv = ["--json", "env", "create", "Acme", "core crm", "UAT", "--type", "sandbox"]
    assert main(argv, environ=env) == 0
    result = _json(capsys)["result"]
    assert result["family_created"] is False  # type: ignore[index]
    assert result["environment"]["access_policy"] == "read_write"  # type: ignore[index]
    with registry_service(env) as service:
        [client] = service.list_clients()
        [family] = service.list_families(client.id)
        assert len(service.list_environments(family.id)) == 2


def test_access_policy_flags(env: dict[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    argv = ["--json", "env", "create", "Acme", "Core", "Dev", "--type", "developer", "--read-only"]
    assert main(argv, environ=env) == 0
    assert _json(capsys)["result"]["environment"]["access_policy"] == "read_only"  # type: ignore[index]
    argv = [
        "--json",
        "env",
        "create",
        "Acme",
        "Core",
        "Prod",
        "--type",
        "production",
        "--read-write",
    ]
    assert main(argv, environ=env) == 0
    assert _json(capsys)["result"]["environment"]["access_policy"] == "read_write"  # type: ignore[index]


def test_second_production_refused(env: dict[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["env", "create", "Acme", "Core", "Prod", "--type", "production"], environ=env) == 0
    capsys.readouterr()
    argv = ["--json", "env", "create", "Acme", "Core", "Prod EU", "--type", "production"]
    assert main(argv, environ=env) == ExitCode.REFUSED
    doc = _json(capsys)
    assert doc["error"] == "registry_conflict"
    assert "production" in str(doc["message"])


def test_bad_type_is_usage(env: dict[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    argv = ["env", "create", "Acme", "Core", "X", "--type", "staging"]
    assert main(argv, environ=env) == ExitCode.USAGE


def test_list_marks_production_and_connection_state(
    env: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    main(["env", "create", "Acme", "Core", "Prod", "--type", "production"], environ=env)
    main(["env", "create", "Acme", "Core", "UAT", "--type", "sandbox"], environ=env)
    capsys.readouterr()
    assert main(["--json", "env", "list", "Acme"], environ=env) == 0
    families = _json(capsys)["result"]["families"]  # type: ignore[index]
    [family] = families
    by_alias = {e["alias"]: e for e in family["environments"]}
    assert by_alias["Prod"]["production"] is True
    assert by_alias["Prod"]["read_only"] is False  # INT-148
    assert by_alias["UAT"]["production"] is False
    for item in by_alias.values():
        assert item["connection_state"] == "not_connected"
        assert item["verified_org_id"] is None
    assert main(["env", "list", "Acme"], environ=env) == 0
    text = capsys.readouterr().out
    assert "PRODUCTION" in text
    assert "[PRODUCTION, read-write" in text  # INT-148
    assert "not connected" in text
    for secret in REGISTERED_SECRETS:
        assert secret not in text


def test_show_and_archive(env: dict[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    main(["env", "create", "Acme", "Core", "UAT", "--type", "sandbox"], environ=env)
    capsys.readouterr()
    assert main(["--json", "env", "show", "Acme", "Core", "uat"], environ=env) == 0
    environment = _json(capsys)["result"]["environment"]  # type: ignore[index]
    assert environment["alias"] == "UAT"
    assert (
        main(["--json", "env", "archive", "Acme", "Core", "UAT"], environ=env) == ExitCode.REFUSED
    )
    assert _json(capsys)["error"] == "cancelled"
    assert main(["env", "archive", "Acme", "Core", "UAT", "--yes"], environ=env) == 0
    capsys.readouterr()
    assert main(["--json", "env", "list", "Acme"], environ=env) == 0
    assert _json(capsys)["result"]["families"][0]["environments"] == []  # type: ignore[index]
    assert main(["--json", "env", "list", "Acme", "--all"], environ=env) == 0
    [item] = _json(capsys)["result"]["families"][0]["environments"]  # type: ignore[index]
    assert item["status"] == "archived"


def test_archive_family_needs_the_flag(
    env: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    main(["env", "create", "Acme", "Core", "UAT", "--type", "sandbox"], environ=env)
    capsys.readouterr()
    assert main(["env", "archive", "Acme", "Core", "--yes"], environ=env) == ExitCode.USAGE
    capsys.readouterr()
    assert main(["env", "archive", "Acme", "Core", "--family", "--yes"], environ=env) == 0
    capsys.readouterr()
    with registry_service(env) as service:
        [client] = service.list_clients()
        assert service.list_families(client.id) == []
        [family] = service.list_families(client.id, include_archived=True)
        [environment] = service.list_environments(family.id)
        assert environment.active
        assert environment.access_policy is AccessPolicy.READ_WRITE


def test_env_under_unknown_client(env: dict[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    argv = ["--json", "env", "create", "Globex", "Core", "UAT", "--type", "sandbox"]
    assert main(argv, environ=env) == ExitCode.REFUSED
    assert _json(capsys)["error"] == "registry_not_found"
