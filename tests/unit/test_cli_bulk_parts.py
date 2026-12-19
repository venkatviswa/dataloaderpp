"""INT-119: the CLI names the parts of a load sent as several Bulk jobs. `job list`
counts them, `job show` lists each part with its own Salesforce job, a part names its
plan's job, and `plan show` lists the plan's jobs and parts. Every value is made up."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from dataloaderpp.cli.main import main
from dataloaderpp.core.journal import JobRecord
from tests.unit.test_bulk_split_run import Split, SplitBulk, remote

SCOPE = ["--workspace", "Accounts", "--client", "Northwind"]


class Cli:
    def __init__(self, setup: Split, capsys: pytest.CaptureFixture[str]) -> None:
        self.setup = setup
        self.capsys = capsys
        self.env = {"DLPP_DATA_DIR": str(setup.tmp / "data")}

    def run(self, *args: str) -> str:
        code = main(list(args), environ=self.env)
        out = self.capsys.readouterr()
        assert code == 0, out.err
        return out.out

    def json(self, *args: str) -> dict[str, Any]:
        doc: dict[str, Any] = json.loads(self.run("--json", *args))
        result: dict[str, Any] = doc["result"]
        return result


@pytest.fixture
def cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Iterator[Cli]:
    setup = Split(tmp_path)
    yield Cli(setup, capsys)
    setup.close()


def sent(cli: Cli) -> tuple[JobRecord, tuple[JobRecord, ...]]:
    job = cli.setup.sent(SplitBulk())
    return job, cli.setup.parts(job)


def test_job_list_counts_the_parts_and_lists_only_the_plans_job(cli: Cli) -> None:
    job, parts = sent(cli)
    out = cli.run("job", "list", *SCOPE)
    assert f"{job.header.id}  bulk_ingest" in out
    assert "in 2 parts" in out
    assert all(part.header.id not in out for part in parts)
    jobs = cli.json("job", "list", *SCOPE)["jobs"]
    assert [(j["id"], j["parts"]) for j in jobs] == [(job.header.id, 2)]


def test_job_show_lists_each_part_with_its_salesforce_job(cli: Cli) -> None:
    job, parts = sent(cli)
    out = cli.run("job", "show", job.header.id, *SCOPE)
    assert "Sent as 2 Bulk jobs, one after another:" in out
    assert f"Part 1 of 2: {parts[0].header.id}  Succeeded" in out
    assert f"(Salesforce job {remote(1)})" in out
    assert f"(Salesforce job {remote(2)})" in out
    assert "parts-2" not in out
    shown = cli.json("job", "show", job.header.id, *SCOPE)["parts"]
    assert [(p["part"], p["id"], p["state"]) for p in shown] == [
        (1, parts[0].header.id, "Succeeded"),
        (2, parts[1].header.id, "Succeeded"),
    ]


def test_a_part_names_the_plans_job_it_belongs_to(cli: Cli) -> None:
    job, parts = sent(cli)
    out = cli.run("job", "show", parts[1].header.id, *SCOPE)
    assert f"Part 2 of 2 of job {job.header.id}" in out
    assert f"Salesforce job: {remote(2)}" in out


def test_plan_show_lists_the_plans_jobs_and_their_parts(cli: Cli) -> None:
    job, parts = sent(cli)
    out = cli.run("plan", "show", job.header.plan_id, *SCOPE)
    assert f"Job {job.header.id}: Succeeded in 2 Bulk jobs" in out
    assert f"Part 2 of 2: {parts[1].header.id}" in out
    assert "bulk_records_per_job: 1" in out
    jobs = cli.json("plan", "show", job.header.plan_id, *SCOPE)["jobs"]
    assert jobs[0]["id"] == job.header.id
    assert [p["part"] for p in jobs[0]["parts"]] == [1, 2]
