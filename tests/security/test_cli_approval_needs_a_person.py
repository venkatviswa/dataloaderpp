"""INT-045, CLI-05, AC-32: only a person at a terminal approves a plan. No flag approves,
piped input never approves, and plan output holds no record value."""

import io
from pathlib import Path

import pytest

from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.main import main
from tests.plan_setup import CSV, PlanSetup

SCOPE = ["--workspace", "Q4", "--client", "Acme"]


@pytest.fixture
def made(tmp_path: Path) -> tuple[dict[str, str], str, str]:
    setup = PlanSetup(tmp_path)
    plan = setup.create()
    phrase = setup.phrase(plan)
    setup.close()
    return {"DLPP_DATA_DIR": str(tmp_path / "data")}, plan.id, phrase


def _approvals(env: dict[str, str], plan_id: str, capsys: pytest.CaptureFixture[str]) -> str:
    capsys.readouterr()
    assert main(["plan", "show", plan_id, *SCOPE], environ=env) == 0
    return capsys.readouterr().out


@pytest.mark.parametrize("flag", ["--yes", "-y", "--force", "--approve", "--confirm"])
def test_no_flag_approves(
    made: tuple[dict[str, str], str, str], flag: str, capsys: pytest.CaptureFixture[str]
) -> None:
    env, plan_id, _ = made
    assert main(["plan", "approve", plan_id, *SCOPE, flag], environ=env) == ExitCode.USAGE
    assert "Not approved" in _approvals(env, plan_id, capsys)


def test_piped_input_never_approves(
    made: tuple[dict[str, str], str, str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    env, plan_id, phrase = made
    monkeypatch.setattr("sys.stdin", io.StringIO(phrase + "\n"))
    assert main(["plan", "approve", plan_id, *SCOPE], environ=env) == ExitCode.APPROVAL_REQUIRED
    assert "Not approved" in _approvals(env, plan_id, capsys)


def test_plan_output_holds_no_record_value(
    made: tuple[dict[str, str], str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    env, plan_id, _ = made
    for args in (["plan", "list", *SCOPE], ["plan", "show", plan_id, *SCOPE]):
        for output in ([], ["--json"]):
            main([*output, *args], environ=env)
            out = capsys.readouterr()
            text = out.out + out.err
            for value in CSV.decode().splitlines()[1:]:
                for cell in value.split(","):
                    assert cell not in text
