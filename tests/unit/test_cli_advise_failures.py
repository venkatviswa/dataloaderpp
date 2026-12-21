"""INT-131: `dlpp advise failures JOB` groups a finished job's failed rows by error code
and field, with a fix for each group, and never prints a record value or Salesforce's
message (boards 31-32)."""

import json
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import tests.plan_setup as plan_setup
from dataloaderpp.application.jobs import SendService
from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.main import main
from dataloaderpp.core.journal import JobApi
from tests.unit.test_collections_run import committed, failed, rolled_back
from tests.unit.test_reconcile_service import FIVE, Setup

SCOPE = ["--workspace", "Q4", "--client", "Acme"]


class Cli:
    def __init__(self, setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
        self.setup = setup
        self.capsys = capsys
        self.env = {"DLPP_DATA_DIR": str(setup.tmp_path / "data")}

    def run(self, *args: str) -> tuple[int, str, str]:
        code = main(list(args), environ=self.env)
        out = self.capsys.readouterr()
        return code, out.out, out.err

    def json(self, *args: str, code: int = 0) -> dict[str, Any]:
        returned, out, _ = self.run("--json", *args)
        assert returned == code, out
        doc: dict[str, Any] = json.loads(out)
        return doc

    def mixed(self) -> str:
        return self.setup.collections_job(
            (committed(1), committed(2)), (failed(3), rolled_back(4)), (failed(5),)
        )


@pytest.fixture
def cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Iterator[Cli]:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    # The test plan names a made-up mapping hash, so the object comes from here.
    monkeypatch.setattr(
        SendService, "mapping_of", lambda *_a, **_k: SimpleNamespace(object="Contact")
    )
    setup = Setup(tmp_path)
    yield Cli(setup, capsys)
    setup.close()


def test_failures_print_groups_counts_and_a_fix_for_each(cli: Cli) -> None:
    job_id = cli.mixed()
    code, out, _ = cli.run("advise", "failures", job_id, *SCOPE)
    assert code == 0, out
    assert "3 failed rows in 2 groups" in out
    assert "REQUIRED_FIELD_MISSING" in out
    assert "LastName" in out
    assert "FIX-REQUIRED" in out
    assert "FIX-ROLLBACK" in out
    assert "no record value or Salesforce message is printed" in out


def test_json_keeps_rule_ids_and_row_numbers(cli: Cli) -> None:
    job_id = cli.mixed()
    result = cli.json("advise", "failures", job_id, *SCOPE)["result"]
    assert result["failed"] == 3
    assert result["rules_version"] == "Advisor rules v1"
    first = result["groups"][0]
    assert first["code"] == "REQUIRED_FIELD_MISSING"
    assert first["field"] == "LastName"
    assert first["input_rows"] == [3, 5]
    assert first["rule_id"] == "FIX-REQUIRED"
    assert first["percent"] == 67
    code, out, _ = cli.run("advise", "failures", job_id, *SCOPE, "--format", "json")
    assert code == 0
    assert json.loads(out)["groups"] == result["groups"]


def test_by_code_joins_the_fields(cli: Cli) -> None:
    job_id = cli.mixed()
    result = cli.json("advise", "failures", job_id, *SCOPE, "--by-code")["result"]
    assert result["grouping"] == "code"
    assert all(group["field"] is None for group in result["groups"])


def test_a_clean_job_and_a_running_job_are_refused(cli: Cli) -> None:
    clean = cli.setup.collections_job(
        (committed(1), committed(2)), (committed(3), committed(4)), (committed(5),)
    )
    doc = cli.json("advise", "failures", clean, *SCOPE, code=ExitCode.REFUSED)
    assert doc["error"] == "review_no_failures"
    running = cli.setup.start(JobApi.REST_COLLECTIONS)
    doc = cli.json("advise", "failures", running, *SCOPE, code=ExitCode.REFUSED)
    assert doc["error"] == "review_not_ended"


def test_the_output_holds_no_record_value_or_message(cli: Cli) -> None:
    job_id = cli.mixed()
    code, text, _ = cli.run("advise", "failures", job_id, *SCOPE)
    assert code == 0
    code, doc, _ = cli.run("--json", "advise", "failures", job_id, *SCOPE)
    assert code == 0
    for out in (text, doc):
        assert "synthetic message" not in out
        for line in FIVE.decode().splitlines()[1:]:
            for cell in line.split(","):
                assert cell not in out


def test_the_scenario_form_still_works(cli: Cli) -> None:
    code, out, _ = cli.run("advise", "--help")
    assert code == 0
    assert "failures" in out
