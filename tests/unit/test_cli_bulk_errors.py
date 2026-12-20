"""INT-120: `dlpp job errors` and `dlpp job retry` work on a Bulk job. The job's upload is
rebuilt from its plan with the schema saved on this computer, its stored result files are
matched to the plan's rows, and retry makes a new table that needs a new plan; nothing is
sent. A load sent as parts (INT-119) is covered across every part. Fake sinks stand in for
Salesforce and every value is made up."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import dataloaderpp.bootstrap as bootstrap
from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.main import main
from dataloaderpp.core.bulk_ingest import IngestJob, IngestJobState
from dataloaderpp.core.journal import JobRecord, ResultKind
from dataloaderpp.core.load_settings import Adapter
from tests.unit._workbench import ACCOUNT
from tests.unit.test_bulk_split_run import COLUMNS, ROWS, Split, SplitBulk
from tests.unit.test_send_service import FakeBulk, Sinks, sinks

SCOPE = ["--workspace", "Accounts", "--client", "Northwind"]
ONE_JOB = "7505g00000QP900"


class OneBulk(FakeBulk):
    """One Bulk job for both rows: row 1 saved, row 2 failed on Phone."""

    def status(self, job_id: str) -> IngestJob:
        self.calls.append("status")
        return IngestJob(id=job_id, state=IngestJobState.JOB_COMPLETE, processed=2, failed=1)

    def results(self, job_id: str, kind: ResultKind, dest: Path) -> None:
        dest.write_bytes(self._result(job_id, kind))

    def _result(self, job_id: str, kind: ResultKind) -> bytes:
        self.calls.append(f"results:{kind.value}")
        return {
            ResultKind.SUCCESS: b'"sf__Id","sf__Created",' + COLUMNS + b"\n"
            b'"001000000000001AAA","true",' + ROWS[1] + b"\n",
            ResultKind.FAILURE: b'"sf__Id","sf__Error",' + COLUMNS + b"\n"
            b'"","REQUIRED_FIELD_MISSING:Required fields are missing: [Phone]:Phone --",'
            + ROWS[2]
            + b"\n",
            ResultKind.UNPROCESSED: COLUMNS + b"\n",
        }[kind]


class Cli:
    def __init__(self, setup: Split, capsys: pytest.CaptureFixture[str]) -> None:
        self.setup = setup
        self.capsys = capsys
        self.env = {"DLPP_DATA_DIR": str(setup.tmp / "data")}

    def run(self, *args: str) -> tuple[int, str, str]:
        code = main(list(args), environ=self.env)
        out = self.capsys.readouterr()
        return code, out.out, out.err

    def json(self, *args: str, code: int = 0) -> dict[str, Any]:
        returned, out, err = self.run("--json", *args)
        assert returned == code, (out, err)
        doc: dict[str, Any] = json.loads(out or err)
        return doc

    def tables(self) -> int:
        return len(
            self.setup.workspaces.list_artifacts(self.setup.ws, active_client=self.setup.cid)
        )


@pytest.fixture
def cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Iterator[Cli]:
    setup = Split(tmp_path)
    monkeypatch.setattr(
        bootstrap,
        "cached_schema",
        lambda environ, environment_id: SimpleNamespace(describe=setup.describe_of),
    )
    yield Cli(setup, capsys)
    setup.close()


def one_job(cli: Cli) -> JobRecord:
    job = cli.setup.started(preferred=Adapter.BULK2)
    cli.setup.send(job, ACCOUNT, Sinks(collections=sinks().collections, bulk=OneBulk()))
    return job


def split_job(cli: Cli) -> JobRecord:
    return cli.setup.sent(SplitBulk(outcomes=("saved", "failed")))


def test_job_errors_groups_a_bulk_jobs_failed_rows(cli: Cli) -> None:
    job = one_job(cli)
    code, out, _ = cli.run("job", "errors", job.header.id, *SCOPE)
    assert code == 0
    assert "1 committed, 1 failed" in out
    assert "Phone  REQUIRED_FIELD_MISSING  1 row (rows 2)" in out
    result = cli.json("job", "errors", job.header.id, *SCOPE)["result"]
    assert result["outcomes"]["committed"] == 1
    assert result["outcomes"]["failed"] == 1
    assert [(g["field"], g["code"], g["rows"]) for g in result["groups"]] == [
        ("Phone", "REQUIRED_FIELD_MISSING", 1)
    ]


def test_job_retry_makes_a_table_of_a_bulk_jobs_failed_rows_and_sends_nothing(
    cli: Cli,
) -> None:
    job = one_job(cli)
    before = cli.tables()
    jobs = len(cli.setup.jobs.list(cli.setup.ws, active_client=cli.setup.cid))
    result = cli.json("job", "retry", job.header.id, *SCOPE)["result"]
    assert result["rows"] == 1
    assert result["retried"] == [2]
    assert cli.tables() == before + 1
    assert len(cli.setup.jobs.list(cli.setup.ws, active_client=cli.setup.cid)) == jobs


def test_errors_and_retry_cover_every_part_of_a_split_load(cli: Cli) -> None:
    job = split_job(cli)
    code, out, _ = cli.run("job", "errors", job.header.id, *SCOPE)
    assert code == 0
    assert "1 committed, 1 failed" in out
    assert "Phone  REQUIRED_FIELD_MISSING  1 row (rows 2)" in out
    result = cli.json("job", "retry", job.header.id, *SCOPE)["result"]
    assert result["retried"] == [2]


def test_a_part_points_to_the_plans_job(cli: Cli) -> None:
    job = split_job(cli)
    part = cli.setup.parts(job)[1]
    doc = cli.json("job", "errors", part.header.id, *SCOPE, code=ExitCode.REFUSED)
    assert job.header.id in doc["message"]


def test_a_bulk_job_with_no_stored_results_says_so_and_changes_nothing(cli: Cli) -> None:
    job = one_job(cli)
    record = cli.setup.record(job.header.id)
    for result in record.results:
        path = cli.setup.workspaces.artifact_path(
            cli.setup.ws, result.artifact_id, active_client=cli.setup.cid
        )
        path.chmod(0o600)  # stored artifacts are read-only; Windows won't unlink them
        path.unlink()
    before = cli.tables()
    for command in ("errors", "retry"):
        doc = cli.json("job", command, job.header.id, *SCOPE, code=ExitCode.REFUSED)
        assert "result files" in doc["message"]
        assert "nothing was changed" in doc["message"]
    assert cli.tables() == before


def test_a_bulk_job_with_no_saved_schema_says_how_to_get_one(
    cli: Cli, monkeypatch: pytest.MonkeyPatch
) -> None:
    job = one_job(cli)
    monkeypatch.setattr(bootstrap, "cached_schema", lambda environ, environment_id: None)
    doc = cli.json("job", "errors", job.header.id, *SCOPE, code=ExitCode.REFUSED)
    assert "no saved sign-in" in doc["message"]


def test_job_export_joins_every_part_of_a_split_load(cli: Cli) -> None:
    job = split_job(cli)
    out_file = cli.setup.tmp / "failures.csv"
    code, out, _ = cli.run(
        "job", "export", job.header.id, *SCOPE, "--kind", "failures", "--out", str(out_file)
    )
    assert code == 0, out
    assert "Saved 1 failure to failures.csv (2 parts joined)." in out
    lines = out_file.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("Input row,")
    assert lines[0].endswith(",Error code,Error message")
    assert lines[1].startswith("2,")
    assert lines[1].endswith(",REQUIRED_FIELD_MISSING,Required fields are missing: [Phone]")


def test_job_export_of_a_bulk_job_with_no_stored_results_says_so(cli: Cli) -> None:
    job = one_job(cli)
    for result in cli.setup.record(job.header.id).results:
        path = cli.setup.workspaces.artifact_path(
            cli.setup.ws, result.artifact_id, active_client=cli.setup.cid
        )
        path.chmod(0o600)  # stored artifacts are read-only; Windows won't unlink them
        path.unlink()
    out_file = cli.setup.tmp / "f.csv"
    doc = cli.json(
        "job",
        "export",
        job.header.id,
        *SCOPE,
        "--kind",
        "failures",
        "--out",
        str(out_file),
        code=ExitCode.REFUSED,
    )
    assert doc["message"] == "Salesforce's results for this job aren't on this computer."
    assert not out_file.exists()
