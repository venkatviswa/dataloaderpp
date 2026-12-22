"""INT-032: `dlpp schema pull`, `mapping check`, `xref build` and `budget estimate` (CLI-04)."""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.main import main
from tests.unit._reads_fakes import (
    BASE,
    FIXTURES,
    SOURCE_ORG,
    TARGET_ORG,
    ReadOpener,
)
from tests.unit._signin_fakes import ACCESS_TOKEN, OTHER_USER_ID, identity
from tests.unit.test_xref_engine import S_BOB, S_JANE, SOURCE, TARGET, FakeReader

OPENER = "dataloaderpp.bootstrap.default_session_opener"
READER = "dataloaderpp.bootstrap.reference_reader"
UAT = ["Acme", "Core", "UAT"]
SCOPE = ["--workspace", "Q4", "--client", "Acme"]
WORK_MAPPING = {
    "schema_version": 1,
    "mapping_id": "work",
    "object": "Work__c",
    "operation": "insert",
    "fields": [{"source": "Name", "target": "Name"}, {"source": "Owner", "target": "OwnerId"}],
}


@pytest.fixture
def opener(monkeypatch: pytest.MonkeyPatch) -> ReadOpener:
    fake = ReadOpener()
    monkeypatch.setattr(OPENER, lambda environ, redactor: fake)
    return fake


@pytest.fixture
def env(tmp_path: Path, opener: ReadOpener, capsys: pytest.CaptureFixture[str]) -> dict[str, str]:
    environ = {"DLPP_DATA_DIR": str(tmp_path / "data")}
    steps = [
        ["client", "create", "Acme"],
        ["env", "create", "Acme", "Core", "UAT", "--type", "sandbox"],
        ["env", "create", "Acme", "Core", "QA", "--type", "sandbox"],
        ["login", *UAT, "--method", "sf-cli", "--alias", "source-dev", "--confirm-org", SOURCE_ORG],
        [
            "login", "Acme", "Core", "QA", "--method", "sf-cli", "--alias", "target-dev",
            "--confirm-org", TARGET_ORG,
        ],
        ["workspace", "create", "Q4", "--client", "Acme"],
    ]  # fmt: skip
    for step in steps:
        assert main(step, environ=environ) == 0, step
    capsys.readouterr()
    for http in opener.http.values():
        http.requests.clear()
    return environ


def _run(
    env: dict[str, str], capsys: pytest.CaptureFixture[str], *args: str, code: int = 0
) -> dict[str, Any]:
    assert main(["--json", *args], environ=env) == code
    out = capsys.readouterr().out
    assert ACCESS_TOKEN not in out
    document: dict[str, Any] = json.loads(out)
    return document


def _env_id(env: dict[str, str], capsys: pytest.CaptureFixture[str], alias: str) -> str:
    found: str = _run(env, capsys, "env", "show", "Acme", "Core", alias)["result"]["environment"][
        "id"
    ]
    return found


def _table(env: dict[str, str], capsys: pytest.CaptureFixture[str], path: Path, text: str) -> str:
    path.write_text(text, encoding="utf-8")
    table: str = _run(env, capsys, "import", str(path), *SCOPE)["result"]["table_id"]
    return table


# schema pull


def test_schema_pull_lists_objects(
    env: dict[str, str], opener: ReadOpener, capsys: pytest.CaptureFixture[str]
) -> None:
    result = _run(env, capsys, "schema", "pull", *UAT)["result"]
    assert result["org_id"] == SOURCE_ORG
    assert result["object_list"] == {"count": 4, "outcome": "fetched", "age_seconds": 0}
    assert opener.http["source-dev"].reads == [f"{BASE}/sobjects/"]


def test_schema_pull_fetches_then_confirms_unchanged(
    env: dict[str, str], opener: ReadOpener, capsys: pytest.CaptureFixture[str]
) -> None:
    http = opener.http["source-dev"]
    first = _run(env, capsys, "schema", "pull", *UAT, "--object", "Account", "--object", "Case")
    assert [(o["name"], o["outcome"]) for o in first["result"]["objects"]] == [
        ("Account", "fetched"),
        ("Case", "fetched"),
    ]
    assert first["result"]["objects"][0]["fields"] == 14
    http.requests.clear()
    second = _run(env, capsys, "schema", "pull", *UAT, "--object", "Account")
    assert second["result"]["objects"][0]["outcome"] == "unchanged"
    assert len(http.requests) == 1
    method, path, headers = http.requests[0]
    assert (method, path) == ("GET", f"{BASE}/sobjects/Account/describe/")
    assert [name for name, _ in headers] == ["If-Modified-Since"]


def test_schema_pull_refresh_fetches_in_full(
    env: dict[str, str], opener: ReadOpener, capsys: pytest.CaptureFixture[str]
) -> None:
    _run(env, capsys, "schema", "pull", *UAT, "--object", "Account")
    opener.http["source-dev"].requests.clear()
    again = _run(env, capsys, "schema", "pull", *UAT, "--object", "Account", "--refresh")
    assert again["result"]["objects"][0]["outcome"] == "fetched"
    assert opener.http["source-dev"].reads == [f"{BASE}/sobjects/Account/describe/"]
    assert opener.http["source-dev"].requests[0][2] == ()


@pytest.mark.parametrize("name", ["Acc-ount", "Account Name", "Ac/count"])
def test_schema_pull_refuses_a_bad_object_name(
    env: dict[str, str], opener: ReadOpener, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    """0.4.0 review: a name that is not an API name refuses (3) before the cache or the
    org is touched, instead of failing inside the cache as an internal error (4)."""
    document = _run(env, capsys, "schema", "pull", *UAT, "--object", name, code=3)
    assert document["error"] == "schema_name_invalid"
    assert name not in document["message"]
    assert opener.http["source-dev"].reads == []


def test_schema_pull_text_says_the_age(
    env: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["schema", "pull", *UAT, "--object", "Account"], environ=env) == 0
    out = capsys.readouterr().out
    assert "Account" in out
    assert "14 fields" in out
    assert "fetched now" in out


def test_unknown_object_is_refused(env: dict[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    document = _run(
        env, capsys, "schema", "pull", *UAT, "--object", "Nope__c", code=ExitCode.REFUSED
    )
    assert document["error"] == "schema_object_not_found"


def test_identity_mismatch_blocks_before_any_read(
    env: dict[str, str], opener: ReadOpener, capsys: pytest.CaptureFixture[str]
) -> None:
    opener.found["source-dev"] = identity(org_id=SOURCE_ORG, user_id=OTHER_USER_ID)
    for args in (
        ["schema", "pull", *UAT, "--object", "Account"],
        ["budget", "estimate", *UAT, "--object", "Account", "--records", "10"],
    ):
        document = _run(env, capsys, *args, code=ExitCode.IDENTITY_MISMATCH)
        assert document["ok"] is False
    assert opener.http["source-dev"].requests == []


# mapping check


def test_mapping_check_reports_readiness(
    env: dict[str, str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    table = _table(
        env,
        capsys,
        tmp_path / "accounts.csv",
        "Company,Legacy Key,Revenue,Internal Notes\nAcme One,K1,10,x\n",
    )
    mapping = FIXTURES / "mapping" / "account-insert.json"
    assert main(
        ["--json", "mapping", "check", str(mapping), *UAT, *SCOPE, "--table", table], environ=env
    ) in (ExitCode.SUCCESS, ExitCode.FINDINGS)
    document = json.loads(capsys.readouterr().out)
    result = document["result"]
    assert result["object"] == "Account"
    assert result["readiness"] in {"PASS_LOCAL", "WARNING", "UNKNOWN"}
    assert document["exit_code"] == (0 if result["readiness"] == "PASS_LOCAL" else 1)
    assert set(result["mapped"]) >= {"Name", "Legacy_Key__c", "AnnualRevenue"}


def test_mapping_check_blocks_a_missing_column(
    env: dict[str, str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    table = _table(env, capsys, tmp_path / "thin.csv", "Revenue\n10\n")
    mapping = FIXTURES / "mapping" / "account-insert.json"
    document = _run(
        env,
        capsys,
        "mapping", "check", str(mapping), *UAT, *SCOPE, "--table", table,
        code=ExitCode.VALIDATION_BLOCKED,
    )  # fmt: skip
    assert document["result"]["readiness"] == "BLOCKED"
    assert any(f["readiness"] == "BLOCKED" for f in document["result"]["findings"])


def test_mapping_check_names_how_each_lookup_finds_its_parent(
    env: dict[str, str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """INT-116: a lookup by the parent's key shows its Bulk header; made-up values only."""
    table = _table(env, capsys, tmp_path / "kids.csv", "Company,Parent Key\nAcme Two,K1\n")
    mapping = tmp_path / "kids.json"
    mapping.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "mapping_id": "kids",
                "object": "Account",
                "operation": "insert",
                "fields": [
                    {"target": "Name", "source": "Company"},
                    {
                        "target": "ParentId",
                        "source": "Parent Key",
                        "lookup": {"object": "Account", "field": "Legacy_Key__c"},
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    assert main(
        ["--json", "mapping", "check", str(mapping), *UAT, *SCOPE, "--table", table], environ=env
    ) in (ExitCode.SUCCESS, ExitCode.FINDINGS)
    parents = json.loads(capsys.readouterr().out)["result"]["parents"]
    assert parents == [
        {
            "field": "ParentId",
            "parent": "Account",
            "match_by": "Legacy_Key__c",
            "header": "Parent.Legacy_Key__c",
        }
    ]
    main(["mapping", "check", str(mapping), *UAT, *SCOPE, "--table", table], environ=env)
    out = capsys.readouterr().out
    assert "ParentId: matches Account by Legacy_Key__c (Bulk header Parent.Legacy_Key__c)" in out


# xref build


@pytest.fixture
def readers(monkeypatch: pytest.MonkeyPatch, opener: ReadOpener) -> None:
    def reader(http: object, api_version: str) -> FakeReader:
        return FakeReader(SOURCE if http is opener.http["source-dev"] else TARGET)

    monkeypatch.setattr(READER, reader)


@pytest.mark.usefixtures("readers")
def test_xref_build_writes_one_file_per_type(
    env: dict[str, str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    table = _table(env, capsys, tmp_path / "work.csv", f"Name,Owner\nOne,{S_JANE}\nTwo,{S_BOB}\n")
    mapping = tmp_path / "work.json"
    mapping.write_text(json.dumps(WORK_MAPPING), encoding="utf-8")
    out = tmp_path / "xref"
    source, target = _env_id(env, capsys, "UAT"), _env_id(env, capsys, "QA")
    args = [
        "xref", "build", "--source", source, "--target", target, "--mapping", str(mapping),
        *SCOPE, "--table", table, "--out", str(out),
    ]  # fmt: skip
    result = _run(env, capsys, *args)["result"]
    assert [t["reference_type"] for t in result["tables"]] == ["user"]
    assert result["tables"][0]["entries"] == 2
    assert result["queries"] >= 2
    written = json.loads((out / "user.json").read_bytes())
    assert {e["source_id"] for e in written["entries"]} == {S_JANE, S_BOB}
    assert written["target_org_id"] == TARGET_ORG
    again = _run(env, capsys, *args, code=ExitCode.REFUSED)
    assert again["ok"] is False
    shutil.rmtree(out)


@pytest.mark.usefixtures("readers")
def test_xref_build_needs_two_environments(
    env: dict[str, str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    table = _table(env, capsys, tmp_path / "work.csv", f"Name,Owner\nOne,{S_JANE}\n")
    mapping = tmp_path / "work.json"
    mapping.write_text(json.dumps(WORK_MAPPING), encoding="utf-8")
    same = _env_id(env, capsys, "UAT")
    document = _run(
        env,
        capsys,
        "xref", "build", "--source", same, "--target", same, "--mapping", str(mapping),
        *SCOPE, "--table", table, "--out", str(tmp_path / "x"),
        code=ExitCode.USAGE,
    )  # fmt: skip
    assert document["ok"] is False
    assert not (tmp_path / "x").exists()


@pytest.mark.usefixtures("readers")
@pytest.mark.parametrize("scope", [["--client", "Other"], ["--unassigned"]])
def test_xref_build_refuses_a_workspace_of_another_client(
    env: dict[str, str],
    opener: ReadOpener,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    scope: list[str],
) -> None:
    """0.4.0 review (ENV-09): both environments must be the workspace's client's; an
    Unassigned workspace is assigned first. Refused before any sign-in."""
    assert main(["client", "create", "Other"], environ=env) == 0
    if scope == ["--unassigned"]:
        assert main(["workspace", "create", "Theirs", "--unassigned"], environ=env) == 0
    else:
        assert main(["workspace", "create", "Theirs", "--client", "Other"], environ=env) == 0
    capsys.readouterr()
    work = tmp_path / "work.csv"
    work.write_text(f"Name,Owner\nOne,{S_JANE}\n", encoding="utf-8")
    theirs = ["--workspace", "Theirs", *scope]
    table = _run(env, capsys, "import", str(work), *theirs)["result"]["table_id"]
    mapping = tmp_path / "work.json"
    mapping.write_text(json.dumps(WORK_MAPPING), encoding="utf-8")
    source, target = _env_id(env, capsys, "UAT"), _env_id(env, capsys, "QA")
    signed_in = list(opener.targets)
    document = _run(
        env,
        capsys,
        "xref", "build", "--source", source, "--target", target, "--mapping", str(mapping),
        *theirs, "--table", table, "--out", str(tmp_path / "x"),
        code=ExitCode.REFUSED,
    )  # fmt: skip
    assert document["error"] == "workspace_environment_mismatch"
    assert opener.targets == signed_in
    assert not (tmp_path / "x").exists()


# budget estimate


def test_budget_estimate_within_budget(
    env: dict[str, str], opener: ReadOpener, capsys: pytest.CaptureFixture[str]
) -> None:
    result = _run(
        env, capsys, "budget", "estimate", *UAT, "--object", "Account", "--records", "500"
    )["result"]
    assert result["adapter"] in {"collections", "bulk2"}
    assert result["api_requests"] >= 1
    assert result["budget"]["state"] in {"within", "warning"}
    assert opener.http["source-dev"].reads == [f"{BASE}/limits/"]


def test_budget_estimate_over_budget_exits_13(
    env: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    document = _run(
        env,
        capsys,
        "budget", "estimate", *UAT, "--object", "Account", "--records", "20000000",
        "--adapter", "collections",
        code=ExitCode.BUDGET_BLOCKED,
    )  # fmt: skip
    assert document["ok"] is False
