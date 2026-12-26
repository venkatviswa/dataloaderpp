"""INT-066: `dlpp plan create` freezes a checked plan and `dlpp run` sends an approved one,
once, with the documented exit codes (CLI-05, CLI-07, AC-32). A fake org answers the
describe, /limits and sObject Collections requests; no network, every value made up."""

from __future__ import annotations

import io
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.main import main
from dataloaderpp.connectors.salesforce.schema import HttpReply
from dataloaderpp.core.mapping import mapping_sha256, parse_mapping
from dataloaderpp.core.quick_load import QuickCheck
from dataloaderpp.core.workspace import VolumeStatus
from tests.unit._reads_fakes import BASE, TARGET_ORG, FakeOrgHttp, ReadOpener
from tests.unit._signin_fakes import ACCESS_TOKEN
from tests.unit.test_masking_strategies import MemoryKeyring

OPENER = "dataloaderpp.bootstrap.default_session_opener"
TERMINAL = "dataloaderpp.cli.commands._shared.is_terminal"
QA = ["Acme", "Core", "QA"]
SCOPE = ["--workspace", "Q4", "--client", "Acme"]
ROWS = "Name,Legacy Key\nAlder Works,QL-001\nBirch Supply,QL-002\n"
MAPPING = {
    "schema_version": 1,
    "mapping_id": "accounts",
    "object": "Account",
    "operation": "insert",
    "fields": [
        {"source": "Name", "target": "Name"},
        {"source": "Legacy Key", "target": "Legacy_Key__c"},
    ],
}
COMPOSITE = f"{BASE}/composite/sobjects"
SAVED = {"id": "001000000000001AAA", "success": True, "errors": []}
SAVED_TWO = {"id": "001000000000002AAA", "success": True, "errors": []}
MISSING = {
    "success": False,
    "errors": [{"statusCode": "REQUIRED_FIELD_MISSING", "message": "x", "fields": ["Name"]}],
}


class WriteOrgHttp(FakeOrgHttp):
    """The fake org, also answering Collections writes with the next scripted reply."""

    def __init__(self) -> None:
        super().__init__()
        self.writes: list[tuple[str, str, bytes]] = []
        self.replies: list[HttpReply | OSError] = []

    def send(
        self, method: str, path: str, body: bytes, *, headers: Sequence[tuple[str, str]]
    ) -> HttpReply:
        if method == "GET":
            return super().send(method, path, body, headers=headers)
        self.writes.append((method, path, body))
        reply = self.replies.pop(0)
        if isinstance(reply, OSError):
            raise reply
        return reply


class Cli:
    def __init__(self, tmp_path: Path, capsys: pytest.CaptureFixture[str], opener: ReadOpener):
        self.tmp = tmp_path
        self.capsys = capsys
        self.opener = opener
        self.env = {"DLPP_DATA_DIR": str(tmp_path / "data")}
        self.http = opener.http["target-dev"]
        assert isinstance(self.http, WriteOrgHttp)

    def run(self, *args: str) -> tuple[int, str, str]:
        code = main(list(args), environ=self.env)
        out = self.capsys.readouterr()
        return code, out.out, out.err

    def json(self, *args: str, code: int = 0) -> dict[str, Any]:
        returned, out, _ = self.run("--json", *args)
        assert returned == code, out
        assert ACCESS_TOKEN not in out
        doc: dict[str, Any] = json.loads(out)
        return doc

    def table(self) -> str:
        source = self.tmp / "accounts.csv"
        source.write_text(ROWS, encoding="utf-8")
        found: str = self.json("import", str(source), *SCOPE)["result"]["table_id"]
        return found

    def mapping(self, changes: dict[str, Any] | None = None) -> Path:
        path = self.tmp / "accounts.mapping.json"
        path.write_text(json.dumps(MAPPING | (changes or {})), encoding="utf-8")
        return path

    def create(self, *extra: str, code: int = 0) -> dict[str, Any]:
        table = self.table()
        return self.json(
            "plan", "create", *QA, *SCOPE, "--table", table, "--mapping", str(self.mapping()),
            *extra, code=code,
        )  # fmt: skip

    def approve(self, plan_id: str, phrase: str, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(TERMINAL, lambda: True)
        monkeypatch.setattr("getpass.getuser", lambda: "venkat")
        monkeypatch.setattr("sys.stdin", io.StringIO(phrase + "\n"))
        assert self.run("plan", "approve", plan_id, *SCOPE)[0] == 0


@pytest.fixture
def cli(tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> Cli:
    opener = ReadOpener()
    opener.http["target-dev"] = WriteOrgHttp()
    monkeypatch.setattr(OPENER, lambda environ, redactor: opener)
    environ = {"DLPP_DATA_DIR": str(tmp_path / "data")}
    steps = [
        ["client", "create", "Acme"],
        ["env", "create", *QA, "--type", "sandbox"],
        ["login", *QA, "--method", "sf-cli", "--alias", "target-dev", "--confirm-org", TARGET_ORG],
        ["workspace", "create", "Q4", "--client", "Acme"],
    ]
    for step in steps:
        assert main(step, environ=environ) == 0, step
    capsys.readouterr()
    return Cli(tmp_path, capsys, opener)


def approved_plan(cli: Cli, monkeypatch: pytest.MonkeyPatch) -> str:
    result = cli.create()["result"]
    cli.approve(result["plan"]["id"], result["phrase"], monkeypatch)
    plan_id: str = result["plan"]["id"]
    return plan_id


# plan create


def test_create_freezes_a_checked_plan_and_never_approves(cli: Cli) -> None:
    result = cli.create()["result"]
    assert result["approved"] is False
    assert result["route"] == "collections"
    assert result["plan"]["operation"] == "insert"
    assert result["plan"]["target_org_id"] == TARGET_ORG
    assert result["approvals"] == []
    assert len(result["phrase"]) > 0
    assert cli.http.writes == []


def test_create_freezes_the_version_it_saved_from_the_file(cli: Cli) -> None:
    """INT-068: the plan names the saved version of the mapping file it was given."""
    result = cli.create()["result"]
    path = cli.tmp / "accounts.mapping.json"
    saved = mapping_sha256(parse_mapping(path.read_bytes()))
    assert result["plan"]["mapping_sha256"] == saved


def test_create_in_text_says_how_to_approve(cli: Cli) -> None:
    table = cli.table()
    code, out, _ = cli.run(
        "plan", "create", *QA, *SCOPE, "--table", table, "--mapping", str(cli.mapping())
    )
    assert code == 0
    assert "Not approved" in out
    assert "dlpp plan approve" in out
    assert "Alder Works" not in out


def test_create_can_ask_for_bulk(cli: Cli) -> None:
    result = cli.create("--api", "bulk2")["result"]
    assert result["route"] == "bulk2"


def test_create_refuses_a_blocked_check_with_exit_10(cli: Cli) -> None:
    table = cli.table()
    broken = cli.mapping({"fields": [{"source": "Name", "target": "No_Such_Field__c"}]})
    doc = cli.json(
        "plan", "create", *QA, *SCOPE, "--table", table, "--mapping", str(broken),
        code=ExitCode.VALIDATION_BLOCKED,
    )  # fmt: skip
    assert doc["error"] == "validation_blocked"
    assert doc["result"]["ready"] is False
    plans = cli.json("plan", "list", *SCOPE)["result"]["plans"]
    assert plans == []


# INT-069: unknown results are planned only when the person accepts them

UNKNOWN = ("1 row(s) could not be fully checked, so their result is unknown.",)


def _unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    """The check leaves one row's result unknown, as a lookup it could not settle would."""
    monkeypatch.setattr(QuickCheck, "unknowns", property(lambda _check: UNKNOWN))


def test_create_refuses_unknown_results_without_accept_unknown(
    cli: Cli, monkeypatch: pytest.MonkeyPatch
) -> None:
    _unknown(monkeypatch)
    doc = cli.create(code=ExitCode.VALIDATION_BLOCKED)
    assert doc["error"] == "unknown_not_accepted"
    assert doc["result"]["unknown"] == list(UNKNOWN)
    assert cli.json("plan", "list", *SCOPE)["result"]["plans"] == []


def test_create_in_text_lists_the_unknown_results_and_the_option(
    cli: Cli, monkeypatch: pytest.MonkeyPatch
) -> None:
    _unknown(monkeypatch)
    table = cli.table()
    code, out, _ = cli.run(
        "plan", "create", *QA, *SCOPE, "--table", table, "--mapping", str(cli.mapping())
    )
    assert code == ExitCode.VALIDATION_BLOCKED
    assert UNKNOWN[0] in out
    assert "--accept-unknown" in out


def test_accept_unknown_plans_but_never_approves(cli: Cli, monkeypatch: pytest.MonkeyPatch) -> None:
    _unknown(monkeypatch)
    result = cli.create("--accept-unknown")["result"]
    assert result["approved"] is False
    assert result["unknown_accepted"] == list(UNKNOWN)
    assert cli.http.writes == []


def test_accept_unknown_never_plans_a_blocked_check(cli: Cli) -> None:
    table = cli.table()
    broken = cli.mapping({"fields": [{"source": "Name", "target": "No_Such_Field__c"}]})
    doc = cli.json(
        "plan", "create", *QA, *SCOPE, "--table", table, "--mapping", str(broken),
        "--accept-unknown", code=ExitCode.VALIDATION_BLOCKED,
    )  # fmt: skip
    assert doc["error"] == "validation_blocked"


# run


def test_run_without_an_approval_exits_14_and_makes_no_request(cli: Cli) -> None:
    plan_id = cli.create()["result"]["plan"]["id"]
    cli.http.requests.clear()
    doc = cli.json("run", plan_id, *SCOPE, code=ExitCode.APPROVAL_REQUIRED)
    assert doc["error"] == "approval_required"
    assert cli.http.requests == []
    assert cli.http.writes == []


def test_run_sends_an_approved_plan_once(cli: Cli, monkeypatch: pytest.MonkeyPatch) -> None:
    plan_id = approved_plan(cli, monkeypatch)
    cli.http.replies = [HttpReply(200, json.dumps([SAVED, SAVED_TWO]).encode())]
    result = cli.json("run", plan_id, *SCOPE)["result"]
    assert result["state"] == "Succeeded"
    assert (result["rows"], result["succeeded"], result["failed"]) == (2, 2, 0)
    [(method, path, body)] = cli.http.writes
    assert (method, path) == ("POST", COMPOSITE)
    assert b"Alder Works" in body
    jobs = cli.json("job", "list", *SCOPE)["result"]["jobs"]
    assert [job["state"] for job in jobs] == ["Succeeded"]


def test_run_in_text_shows_counts_not_values(cli: Cli, monkeypatch: pytest.MonkeyPatch) -> None:
    plan_id = approved_plan(cli, monkeypatch)
    cli.http.replies = [HttpReply(200, json.dumps([SAVED, SAVED_TWO]).encode())]
    code, out, _ = cli.run("run", plan_id, *SCOPE)
    assert code == 0
    assert "2 rows by REST Collections: 2 saved, 0 failed" in out
    assert "Alder Works" not in out


def test_a_partial_run_exits_20(cli: Cli, monkeypatch: pytest.MonkeyPatch) -> None:
    plan_id = approved_plan(cli, monkeypatch)
    cli.http.replies = [HttpReply(200, json.dumps([SAVED, MISSING]).encode())]
    doc = cli.json("run", plan_id, *SCOPE, code=ExitCode.PARTIAL)
    assert doc["error"] == "partial"
    assert doc["result"]["state"] == "Partial"
    assert (doc["result"]["succeeded"], doc["result"]["failed"]) == (1, 1)


def test_an_unanswered_run_exits_21(cli: Cli, monkeypatch: pytest.MonkeyPatch) -> None:
    plan_id = approved_plan(cli, monkeypatch)
    cli.http.replies = [OSError("connection reset")]
    doc = cli.json("run", plan_id, *SCOPE, code=ExitCode.UNKNOWN_OUTCOME)
    assert doc["result"]["state"] == "Unknown"
    assert doc["result"]["unknown"] == 2


def test_an_all_failed_run_exits_1(cli: Cli, monkeypatch: pytest.MonkeyPatch) -> None:
    plan_id = approved_plan(cli, monkeypatch)
    cli.http.replies = [HttpReply(200, json.dumps([MISSING, MISSING]).encode())]
    doc = cli.json("run", plan_id, *SCOPE, code=ExitCode.FINDINGS)
    assert doc["result"]["state"] == "Failed"


def test_one_approval_sends_a_plan_once(cli: Cli, monkeypatch: pytest.MonkeyPatch) -> None:
    plan_id = approved_plan(cli, monkeypatch)
    cli.http.replies = [HttpReply(200, json.dumps([SAVED, SAVED_TWO]).encode())]
    cli.json("run", plan_id, *SCOPE)
    cli.http.requests.clear()
    doc = cli.json("run", plan_id, *SCOPE, code=ExitCode.APPROVAL_REQUIRED)
    assert doc["error"] == "approval_used"
    assert cli.http.requests == []
    assert len(cli.http.writes) == 1
    # A new approval sends it again, as a new job.
    phrase = cli.json("plan", "show", plan_id, *SCOPE)["result"]["phrase"]
    cli.approve(plan_id, phrase, monkeypatch)
    cli.http.replies = [HttpReply(200, json.dumps([SAVED, SAVED_TWO]).encode())]
    cli.json("run", plan_id, *SCOPE)
    assert len(cli.http.writes) == 2
    jobs = cli.json("job", "list", *SCOPE)["result"]["jobs"]
    assert [job["state"] for job in jobs] == ["Succeeded", "Succeeded"]


def test_run_has_no_option_that_approves(cli: Cli) -> None:
    plan_id = cli.create()["result"]["plan"]["id"]
    for flag in ("--yes", "--approve", "--force"):
        code, _, _ = cli.run("run", plan_id, *SCOPE, flag)
        assert code == ExitCode.USAGE
    assert cli.http.writes == []


# INT-143: a strict workspace plans here, and the strict release checks decide


class Encrypted:
    def check(self, folder: Path) -> VolumeStatus:
        return VolumeStatus.ENCRYPTED


def test_a_strict_workspace_reaches_the_strict_release_check(
    cli: Cli, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`dlpp plan create` is the workbench's load, not Quick Load (QL-04), so a strict
    client is no longer turned away at the door: the plan service's release check refuses
    the raw table (tests/unit/test_strict_load_route.py plans an approved masked one)."""
    monkeypatch.setattr("dataloaderpp.bootstrap.OsVolumeProbe", Encrypted)
    keyring = MemoryKeyring()
    monkeypatch.setattr("dataloaderpp.bootstrap.OsKeyringStore", lambda: keyring)
    assert cli.run("privacy", "strict", "on", "--client", "Acme")[0] == 0
    returned, out, _ = cli.run("--json", *create_args(cli))
    doc = json.loads(out)
    assert returned != 0
    assert doc["error"] == "strict_release_artifact", doc
    assert "isn't a masked table" in doc["message"]
    assert cli.http.writes == []


def create_args(cli: Cli) -> list[str]:
    table = cli.table()
    return ["plan", "create", *QA, *SCOPE, "--table", table, "--mapping", str(cli.mapping())]
