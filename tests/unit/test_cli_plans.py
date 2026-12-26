"""INT-045: `dlpp plan list`, `show` and `approve` (CLI-05, CLI-07, AC-32). Approving
needs a person typing the plan's phrase at a terminal; the CLI records the approval with
the terminal method and the operating-system user name."""

import io
import json
from pathlib import Path
from typing import Any

import pytest

from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.main import main
from dataloaderpp.core.models import ExecutionPlan
from dataloaderpp.core.registry import ExpectedType
from tests.plan_setup import PlanSetup

SCOPE = ["--workspace", "Q4", "--client", "Acme"]
TERMINAL = "dataloaderpp.cli.commands._shared.is_terminal"


class Cli:
    def __init__(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        setup = PlanSetup(tmp_path)
        self.plan: ExecutionPlan = setup.create()
        self.phrase = setup.phrase(self.plan)
        self.workspace_id = setup.workspace.id
        setup.close()
        self.capsys = capsys
        self.env = {"DLPP_DATA_DIR": str(tmp_path / "data")}

    def run(self, *args: str) -> tuple[int, str, str]:
        code = main(list(args), environ=self.env)
        out = self.capsys.readouterr()
        return code, out.out, out.err

    def json(self, *args: str, code: int = 0) -> dict[str, Any]:
        returned, out, _ = self.run("--json", *args)
        assert returned == code, out
        doc: dict[str, Any] = json.loads(out)
        return doc

    def show(self) -> dict[str, Any]:
        result: dict[str, Any] = self.json("plan", "show", self.plan.id, *SCOPE)["result"]
        return result


@pytest.fixture
def cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Cli:
    return Cli(tmp_path, capsys)


@pytest.fixture
def terminal(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    monkeypatch.setattr(TERMINAL, lambda: True)
    monkeypatch.setattr("getpass.getuser", lambda: "venkat")
    return monkeypatch


# list and show


def test_list_in_text_and_json(cli: Cli) -> None:
    code, out, _ = cli.run("plan", "list", *SCOPE)
    assert code == 0
    assert cli.plan.id in out
    assert "insert" in out
    assert "not approved" in out
    plans = cli.json("plan", "list", *SCOPE)["result"]["plans"]
    assert [p["id"] for p in plans] == [cli.plan.id]
    assert plans[0]["approved"] is False
    assert plans[0]["operation"] == "insert"
    assert plans[0]["target_environment"] == "Acme UAT"


def test_list_of_a_workspace_with_no_plans(cli: Cli) -> None:
    assert main(["workspace", "create", "Q1", "--client", "Acme"], environ=cli.env) == 0
    cli.capsys.readouterr()
    code, out, _ = cli.run("plan", "list", "--workspace", "Q1", "--client", "Acme")
    assert code == 0
    assert "No plans" in out
    assert cli.json("plan", "list", "--workspace", "Q1", "--client", "Acme")["result"] == {
        "plans": []
    }


def test_show_in_text_and_json(cli: Cli) -> None:
    code, out, _ = cli.run("plan", "show", cli.plan.id, *SCOPE)
    assert code == 0
    assert cli.plan.plan_hash in out
    assert cli.phrase in out
    assert "Acme UAT" in out
    assert "Not approved" in out
    result = cli.show()
    assert result["plan"]["id"] == cli.plan.id
    assert result["plan"]["plan_hash"] == cli.plan.plan_hash
    assert result["environment"]["alias"] == "Acme UAT"
    assert result["phrase"] == cli.phrase
    assert result["approved"] is False
    assert result["approvals"] == []


def test_an_unknown_plan_is_refused(cli: Cli) -> None:
    doc = cli.json("plan", "show", "plan_" + "0" * 32, *SCOPE, code=ExitCode.REFUSED)
    assert doc["error"] == "plan_not_found"


# approve


def test_approve_with_the_phrase_at_a_terminal(cli: Cli, terminal: pytest.MonkeyPatch) -> None:
    terminal.setattr("sys.stdin", io.StringIO(f" {cli.phrase.upper()} \n"))
    code, out, err = cli.run("plan", "approve", cli.plan.id, *SCOPE)
    assert code == 0
    assert cli.phrase in err
    assert "Approved plan" in out
    result = cli.show()
    assert result["approved"] is True
    [approval] = result["approvals"]
    assert approval["method"] == "terminal"
    assert approval["approved_by"] == "venkat"
    assert approval["plan_hash"] == cli.plan.plan_hash


def test_approve_in_json_prints_one_document(cli: Cli, terminal: pytest.MonkeyPatch) -> None:
    terminal.setattr("sys.stdin", io.StringIO(cli.phrase + "\n"))
    code, out, err = cli.run("--json", "plan", "approve", cli.plan.id, *SCOPE)
    assert code == 0
    doc = json.loads(out)
    assert doc["result"]["approval"]["plan_id"] == cli.plan.id
    assert doc["result"]["approved"] is True
    assert cli.phrase in err


def test_a_wrong_phrase_records_nothing(cli: Cli, terminal: pytest.MonkeyPatch) -> None:
    terminal.setattr("sys.stdin", io.StringIO("wrong\n"))
    doc = cli.json("plan", "approve", cli.plan.id, *SCOPE, code=ExitCode.APPROVAL_REQUIRED)
    assert doc["error"] == "confirmation_mismatch"
    assert cli.show()["approvals"] == []


def test_an_empty_answer_records_nothing(cli: Cli, terminal: pytest.MonkeyPatch) -> None:
    terminal.setattr("sys.stdin", io.StringIO(""))
    doc = cli.json("plan", "approve", cli.plan.id, *SCOPE, code=ExitCode.APPROVAL_REQUIRED)
    assert doc["error"] == "confirmation_mismatch"
    assert cli.show()["approvals"] == []


def test_without_a_terminal_nothing_is_asked_or_recorded(
    cli: Cli, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(TERMINAL, lambda: False)
    stdin = io.StringIO(cli.phrase + "\n")
    monkeypatch.setattr("sys.stdin", stdin)
    code, _, err = cli.run("plan", "approve", cli.plan.id, *SCOPE)
    assert code == ExitCode.APPROVAL_REQUIRED
    assert "terminal" in err
    assert stdin.tell() == 0
    doc = cli.json("plan", "approve", cli.plan.id, *SCOPE, code=ExitCode.APPROVAL_REQUIRED)
    assert doc["error"] == "approval_required"
    assert cli.show()["approvals"] == []


def test_an_archived_workspace_is_refused_before_asking(
    cli: Cli, terminal: pytest.MonkeyPatch
) -> None:
    assert main(["workspace", "archive", "Q4", "--client", "Acme", "--yes"], environ=cli.env) == 0
    cli.capsys.readouterr()
    stdin = io.StringIO(cli.phrase + "\n")
    terminal.setattr("sys.stdin", stdin)
    doc = cli.json(
        "plan",
        "approve",
        cli.plan.id,
        "--workspace",
        cli.workspace_id,
        "--client",
        "Acme",
        code=ExitCode.REFUSED,
    )
    assert doc["error"] == "registry_archived"
    assert stdin.tell() == 0


def test_an_unknown_user_name_is_recorded_as_such(
    cli: Cli, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_user() -> str:
        raise OSError

    monkeypatch.setattr(TERMINAL, lambda: True)
    monkeypatch.setattr("getpass.getuser", no_user)
    monkeypatch.setattr("sys.stdin", io.StringIO(cli.phrase + "\n"))
    code, _, _ = cli.run("plan", "approve", cli.plan.id, *SCOPE)
    assert code == 0
    [approval] = cli.show()["approvals"]
    assert approval["approved_by"] == "terminal user"


def test_list_marks_an_approved_plan(cli: Cli, terminal: pytest.MonkeyPatch) -> None:
    terminal.setattr("sys.stdin", io.StringIO(cli.phrase + "\n"))
    assert cli.run("plan", "approve", cli.plan.id, *SCOPE)[0] == 0
    code, out, _ = cli.run("plan", "list", *SCOPE)
    assert code == 0
    assert "not approved" not in out
    assert "approved" in out
    code, out, _ = cli.run("plan", "show", cli.plan.id, *SCOPE)
    assert "Approved by venkat" in out


# INT-148: production asks for the acknowledgement before the code


@pytest.fixture
def production(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Cli:
    made = Cli.__new__(Cli)
    setup = PlanSetup(tmp_path)
    prod = setup.environment(ExpectedType.PRODUCTION, "Acme Prod")
    made.plan = setup.create(setup.request(prod))
    made.phrase = setup.phrase(made.plan)
    made.workspace_id = setup.workspace.id
    setup.close()
    made.capsys = capsys
    made.env = {"DLPP_DATA_DIR": str(tmp_path / "data")}
    return made


def test_production_asks_for_yes_before_the_code(
    production: Cli, terminal: pytest.MonkeyPatch
) -> None:
    terminal.setattr("sys.stdin", io.StringIO(f"yes\n{production.phrase}\n"))
    code, out, err = production.run("plan", "approve", production.plan.id, *SCOPE)
    assert code == 0, err
    assert "This is a production load. Type yes if you understand:" in err
    assert "production acknowledged" in out
    [approval] = production.show()["approvals"]
    assert approval["production_acknowledged"] is True


def test_production_without_yes_records_nothing(
    production: Cli, terminal: pytest.MonkeyPatch
) -> None:
    terminal.setattr("sys.stdin", io.StringIO(f"no\n{production.phrase}\n"))
    doc = production.json(
        "plan", "approve", production.plan.id, *SCOPE, code=ExitCode.APPROVAL_REQUIRED
    )
    assert doc["error"] == "production_not_acknowledged"
    assert production.show()["approvals"] == []
