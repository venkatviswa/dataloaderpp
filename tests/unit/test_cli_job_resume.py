"""INT-127 and INT-132: `dlpp job resume` settles a Bulk job a closed app or an ended
terminal left behind. One that never uploaded is marked with every row not sent; one
Salesforce has is watched to its end. Nothing is sent again, and a REST Collections job, a
part, a job another run holds and an org that isn't the plan's are refused. A fake port
stands in for the recovery service where Salesforce would be asked; every name and value
here is made up."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

import dataloaderpp.cli.commands.jobs as jobs_command
import tests.plan_setup as plan_setup
from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.main import main
from dataloaderpp.core.bindings import OrgBindingMismatchError
from dataloaderpp.core.journal import JobApi, JobRunningError, RowsMayHaveGoneError
from dataloaderpp.core.models import JobState
from tests.unit.test_reconcile_service import FIVE, Setup
from tests.unit.test_ui_jobs_recovery import REMOTE, FakeRecovery

SCOPE = ["--workspace", "Q4", "--client", "Acme"]


class Cli:
    def __init__(self, setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
        self.setup = setup
        self.capsys = capsys
        self.env = {"DLPP_DATA_DIR": str(setup.tmp_path / "data")}
        self.recovery = FakeRecovery(setup)  # type: ignore[arg-type]

    def run(self, *args: str) -> tuple[int, str, str]:
        code = main(list(args), environ=self.env)
        out = self.capsys.readouterr()
        return code, out.out, out.err

    def json(self, *args: str, code: int = 0) -> dict[str, Any]:
        returned, out, _ = self.run("--json", *args)
        assert returned == code, out
        doc: dict[str, Any] = json.loads(out)
        return doc

    def submitting(self, api: JobApi) -> str:
        setup = self.setup
        job_id = setup.start(api)
        setup.jobs.begin_submit(setup.workspace.id, job_id, active_client=setup.client.id)
        return job_id

    def lost_bulk(self) -> str:
        job_id = self.submitting(JobApi.BULK_INGEST)
        self.recovery.lost.append(job_id)
        return job_id

    def left_bulk(self) -> str:
        job_id = self.submitting(JobApi.BULK_INGEST)
        setup = self.setup
        setup.jobs.submitted(setup.workspace.id, job_id, REMOTE, active_client=setup.client.id)
        return job_id

    def state(self, job_id: str) -> JobState:
        setup = self.setup
        return setup.jobs.get(setup.workspace.id, job_id, active_client=setup.client.id).last.state


@pytest.fixture
def cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Iterator[Cli]:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    setup = Setup(tmp_path)
    made = Cli(setup, capsys)
    yield made
    setup.close()


@pytest.fixture
def faked(cli: Cli, monkeypatch: pytest.MonkeyPatch) -> Cli:
    monkeypatch.setattr(jobs_command, "JobRecovery", lambda _environ: cli.recovery)
    return cli


def test_a_lost_bulk_job_is_marked_with_every_row_not_sent(faked: Cli) -> None:
    job_id = faked.lost_bulk()
    code, out, _ = faked.run("job", "resume", job_id, *SCOPE)
    assert code == ExitCode.FINDINGS
    assert "stopped before uploading any rows, so none reached Salesforce" in out
    assert "5 rows marked not sent" in out
    assert faked.recovery.marked == [job_id]
    assert faked.recovery.watched == []
    assert faked.state(job_id) is JobState.FAILED


def test_a_lost_bulk_job_in_json(faked: Cli) -> None:
    job_id = faked.lost_bulk()
    doc = faked.json("job", "resume", job_id, *SCOPE, code=ExitCode.FINDINGS)
    assert doc["error"] == "job_failed"
    assert doc["result"]["action"] == "marked_not_sent"
    assert doc["result"]["unprocessed"] == 5


def test_a_job_left_at_salesforce_is_watched_to_its_end(faked: Cli) -> None:
    job_id = faked.left_bulk()
    code, out, _ = faked.run("job", "resume", job_id, *SCOPE)
    assert code == ExitCode.SUCCESS
    assert f"Job {job_id} succeeded" in out
    assert faked.recovery.watched == [job_id]
    assert faked.recovery.marked == []
    assert faked.json("job", "show", job_id, *SCOPE)["result"]["job"]["state"] == "Succeeded"


@pytest.mark.parametrize(
    ("error", "code", "name"),
    [
        (JobRunningError(), ExitCode.REFUSED, "job_running"),
        (RowsMayHaveGoneError(), ExitCode.REFUSED, "rows_may_have_gone"),
        (OrgBindingMismatchError("00DSYNTH0000001", "00DSYNTH0000002"), 12, "org_binding_mismatch"),
    ],
)
def test_a_refused_watch_leaves_the_job_as_it_was(
    faked: Cli, error: Exception, code: int, name: str
) -> None:
    job_id = faked.left_bulk()
    faked.recovery.watch_error = error
    doc = faked.json("job", "resume", job_id, *SCOPE, code=code)
    assert doc["error"] == name
    assert faked.state(job_id) is JobState.RUNNING


def test_a_collections_job_is_refused_and_stays_unknown(faked: Cli) -> None:
    job_id = faked.submitting(JobApi.REST_COLLECTIONS)
    code, _, err = faked.run("job", "resume", job_id, *SCOPE)
    assert code == ExitCode.REFUSED
    assert "REST Collections" in err
    assert faked.state(job_id) is JobState.UNKNOWN
    assert faked.recovery.watched == []


def test_marking_needs_the_schema_saved_for_the_target(cli: Cli) -> None:
    """The real port rebuilds the rows from the schema saved on this computer, with no
    sign-in; with none saved it says so and the job stays Unknown."""
    job_id = cli.submitting(JobApi.BULK_INGEST)
    code, _, err = cli.run("job", "resume", job_id, *SCOPE)
    assert code == ExitCode.REFUSED
    assert "no saved sign-in" in err
    assert cli.state(job_id) is JobState.UNKNOWN
