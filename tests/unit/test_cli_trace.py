"""INT-133: `dlpp trace` prints where every input row went, for a table or a job, in text
and JSON, never a value."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

import tests.plan_setup as plan_setup
from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.core.journal import JobApi
from tests.unit.test_cli_jobs import SCOPE, Cli
from tests.unit.test_reconcile_service import FIVE, Setup


@pytest.fixture
def cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Iterator[Cli]:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    setup = Setup(tmp_path)
    yield Cli(setup, capsys)
    setup.close()


def test_a_table_in_text_and_json(cli: Cli) -> None:
    table = cli.setup.table.id
    code, out, _ = cli.run("trace", table, *SCOPE)
    assert code == 0
    assert f"Trace of table {table}" in out
    assert "Import: 5 in, 5 out" in out
    assert "every row is accounted for" in out
    result = cli.json("trace", table, *SCOPE)["result"]
    assert result["rows_start"] == 5
    assert result["stages"][0]["stage"] == "import"
    assert result["accounted"] is True


def test_an_ended_job_shows_the_load_stage(cli: Cli) -> None:
    job_id = cli.mixed()
    code, out, _ = cli.run("trace", "--job", job_id, *SCOPE)
    assert code == 0
    assert f"(job {job_id})" in out
    assert "Load: 5 in, 3 committed" in out
    assert "failed" in out
    assert "rolled back" in out
    for value in ("Ann", "555-0100"):
        assert value not in out
    result = cli.json("trace", "--job", job_id, *SCOPE)["result"]
    load = result["stages"][-1]
    assert (load["stage"], load["rows_in"], load["rows_out"]) == ("load", 5, 3)


def test_a_running_job_says_the_load_has_not_ended(cli: Cli) -> None:
    job_id = cli.setup.start(JobApi.REST_COLLECTIONS)
    code, out, _ = cli.run("trace", "--job", job_id, *SCOPE)
    assert code == 0
    assert "Load:" not in out
    assert "The load hasn't ended" in out


def test_naming_both_or_neither_is_refused(cli: Cli) -> None:
    code, _, err = cli.run("trace", *SCOPE)
    assert code == ExitCode.USAGE
    assert "Name a table" in err
    code, _, _ = cli.run("trace", cli.setup.table.id, "--job", "job_" + "0" * 32, *SCOPE)
    assert code == ExitCode.USAGE


def test_an_unknown_table_is_refused(cli: Cli) -> None:
    code, _, _ = cli.run("trace", "art_" + "0" * 32, *SCOPE)
    assert code != 0
