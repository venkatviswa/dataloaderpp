"""INT-045: `dlpp job list`, `show`, `errors` and `retry` (CLI-07, §11.3). Errors and
retry read the stored result files of an ended job; a Bulk job needs its upload rebuilt
from the schema saved for its target (INT-120; the Bulk cases are in test_cli_bulk_errors)."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

import tests.plan_setup as plan_setup
from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.main import main
from dataloaderpp.core.bulk_ingest import IngestJob, IngestJobState, JobDiagnostics
from dataloaderpp.core.journal import JobApi
from tests.unit.test_bulk_ingest_run import REMOTE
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
            (committed(1), committed(2)), (failed(3), rolled_back(4)), (committed(5),)
        )


@pytest.fixture
def cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Iterator[Cli]:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    setup = Setup(tmp_path)
    yield Cli(setup, capsys)
    setup.close()


# list and show


def test_list_in_text_and_json(cli: Cli) -> None:
    job_id = cli.mixed()
    code, out, _ = cli.run("job", "list", *SCOPE)
    assert code == 0
    assert job_id in out
    assert "Partial" in out
    jobs = cli.json("job", "list", *SCOPE)["result"]["jobs"]
    assert [j["id"] for j in jobs] == [job_id]
    assert jobs[0]["state"] == "Partial"
    assert jobs[0]["api"] == JobApi.REST_COLLECTIONS.value
    assert jobs[0]["plan_id"] == cli.setup.plan.id


def test_list_with_no_jobs(cli: Cli) -> None:
    code, out, _ = cli.run("job", "list", *SCOPE)
    assert code == 0
    assert "No jobs" in out


def test_show_in_text_and_json(cli: Cli) -> None:
    job_id = cli.mixed()
    code, out, _ = cli.run("job", "show", job_id, *SCOPE)
    assert code == 0
    assert "Partial" in out
    assert "3 succeeded" in out
    result = cli.json("job", "show", job_id, *SCOPE)["result"]
    assert result["job"]["id"] == job_id
    assert result["job"]["state"] == "Partial"
    assert result["job"]["succeeded"] == 3
    assert result["header"]["expected"] == 5
    assert {r["kind"] for r in result["results"]} >= {"success", "failure"}
    assert [e["seq"] for e in result["events"]] == list(range(1, len(result["events"]) + 1))


def test_an_unknown_job_is_refused(cli: Cli) -> None:
    doc = cli.json("job", "show", "job_" + "0" * 32, *SCOPE, code=ExitCode.REFUSED)
    assert doc["error"] == "job_not_found"


# errors


def test_errors_in_text_and_json(cli: Cli) -> None:
    job_id = cli.mixed()
    code, out, _ = cli.run("job", "errors", job_id, *SCOPE)
    assert code == 0
    assert "REQUIRED_FIELD_MISSING" in out
    assert "LastName" in out
    assert "3 committed" in out
    result = cli.json("job", "errors", job_id, *SCOPE)["result"]
    assert result["outcomes"]["committed"] == 3
    assert result["outcomes"]["failed"] == 1
    assert result["outcomes"]["rolled_back"] == 1
    groups = result["groups"]
    assert {
        "field": "LastName",
        "code": "REQUIRED_FIELD_MISSING",
        "rows": 1,
        "first_rows": [3],
    } in (groups)


def test_errors_of_a_clean_job(cli: Cli) -> None:
    job_id = cli.setup.collections_job(
        (committed(1), committed(2)), (committed(3), committed(4)), (committed(5),)
    )
    code, out, _ = cli.run("job", "errors", job_id, *SCOPE)
    assert code == 0
    assert "No errors" in out
    assert cli.json("job", "errors", job_id, *SCOPE)["result"]["groups"] == []


def test_errors_of_a_job_that_has_not_ended(cli: Cli) -> None:
    job_id = cli.setup.start(JobApi.REST_COLLECTIONS)
    doc = cli.json("job", "errors", job_id, *SCOPE, code=ExitCode.REFUSED)
    assert doc["error"] == "reconcile_job_not_ended"


# retry


def test_retry_makes_a_table_of_the_safe_rows(cli: Cli) -> None:
    job_id = cli.mixed()
    code, out, _ = cli.run("job", "retry", job_id, *SCOPE)
    assert code == 0
    assert "2 rows" in out
    assert "new plan" in out
    result = cli.json("job", "retry", job_id, *SCOPE)["result"]
    assert result["rows"] == 2
    assert result["artifact_id"].startswith("art_")
    assert result["retried"] == [3, 4]
    assert {(h["row"], h["reason"]) for h in result["held"]} == {
        (1, "committed"),
        (2, "committed"),
        (5, "committed"),
    }


def test_retry_with_codes_holds_other_failures(cli: Cli) -> None:
    job_id = cli.mixed()
    result = cli.json("job", "retry", job_id, *SCOPE, "--code", "DUPLICATE_VALUE")["result"]
    assert result["retried"] == [4]
    assert (3, "other_code") in {(h["row"], h["reason"]) for h in result["held"]}
    result = cli.json(
        "job", "retry", job_id, *SCOPE, "--code", "REQUIRED_FIELD_MISSING", "--code", "X"
    )["result"]
    assert result["retried"] == [3, 4]


def test_nothing_to_retry_is_refused(cli: Cli) -> None:
    job_id = cli.setup.collections_job(
        (committed(1), committed(2)), (committed(3), committed(4)), (committed(5),)
    )
    doc = cli.json("job", "retry", job_id, *SCOPE, code=ExitCode.REFUSED)
    assert doc["error"] == "reconcile_nothing_to_retry"


# Bulk jobs wait on connecting


@pytest.mark.parametrize("command", ["errors", "retry"])
def test_a_bulk_job_needs_the_schema_saved_for_its_target(cli: Cli, command: str) -> None:
    """INT-120: a Bulk job's errors and retry rebuild its upload from the schema saved on
    this computer; with none saved, the command says so and changes nothing."""
    job_id = cli.setup.bulk_job()
    code, _, err = cli.run("job", command, job_id, *SCOPE)
    assert code == ExitCode.REFUSED
    assert "no saved sign-in" in err
    doc = cli.json("job", command, job_id, *SCOPE, code=ExitCode.REFUSED)
    assert doc["error"] == "reconcile_input_invalid"


def test_a_bulk_job_can_be_listed_and_shown(cli: Cli) -> None:
    job_id = cli.setup.bulk_job()
    code, out, _ = cli.run("job", "show", job_id, *SCOPE)
    assert code == 0
    assert "Salesforce job:" in out
    assert cli.json("job", "show", job_id, *SCOPE)["result"]["header"]["api"] == (
        JobApi.BULK_INGEST.value
    )


def test_job_output_holds_no_record_value(cli: Cli) -> None:
    job_id = cli.mixed()
    for command in ("show", "errors", "retry"):
        for output in ([], ["--json"]):
            _, out, err = cli.run(*output, "job", command, job_id, *SCOPE)
            for line in FIVE.decode().splitlines()[1:]:
                for cell in line.split(","):
                    if len(cell) > 2:
                        assert cell not in out + err
            assert "synthetic message" not in out + err


# INT-124: why a Bulk job failed or ran slowly

DIAGNOSED = IngestJob(
    id=REMOTE,
    state=IngestJobState.JOB_COMPLETE,
    processed=4,
    failed=1,
    diagnostics=JobDiagnostics(
        error_message="InvalidBatch : Field name not found : Synthetic_Field__c",
        retries=12,
        total_processing_ms=8000,
        api_active_processing_ms=7000,
        apex_processing_ms=6000,
        job_type="V2Ingest",
        concurrency_mode="Parallel",
    ),
)


def test_show_prints_retries_times_and_hints(cli: Cli) -> None:
    job_id = cli.setup.bulk_job(DIAGNOSED)
    code, out, _ = cli.run("job", "show", job_id, *SCOPE)
    assert code == 0
    assert "Retries: 12" in out
    assert "Processing time: 8.0 s (API 7.0 s, automation 6.0 s)" in out
    assert "smaller parts" in out
    assert "triggers, flows or other automation" in out
    assert "Salesforce left a message about this job" in out
    diagnosis = cli.json("job", "show", job_id, *SCOPE)["result"]["diagnosis"]
    assert diagnosis["retries"] == 12
    assert diagnosis["apex_processing_ms"] == 6000
    assert diagnosis["has_message"] is True
    assert [h["id"] for h in diagnosis["hints"]] == ["JOB-RETRIES", "JOB-AUTOMATION"]


def test_show_keeps_salesforces_message_off_the_terminal(cli: Cli) -> None:
    job_id = cli.setup.bulk_job(DIAGNOSED)
    for output in ([], ["--json"]):
        _, out, err = cli.run(*output, "job", "show", job_id, *SCOPE)
        assert "Synthetic_Field__c" not in out + err


def test_show_leaves_out_what_salesforce_did_not_say(cli: Cli) -> None:
    job_id = cli.setup.bulk_job()
    code, out, _ = cli.run("job", "show", job_id, *SCOPE)
    assert code == 0
    assert "Retries" not in out
    assert "Processing time" not in out
    assert "Salesforce left a message" not in out
    assert cli.json("job", "show", job_id, *SCOPE)["result"]["diagnosis"]["retries"] is None


def test_a_rest_job_has_no_diagnosis(cli: Cli) -> None:
    job_id = cli.mixed()
    assert cli.json("job", "show", job_id, *SCOPE)["result"]["diagnosis"] is None


# export (INT-130)


def test_export_saves_the_failures_and_prints_no_value(cli: Cli) -> None:
    job_id = cli.mixed()
    out_file = cli.setup.tmp_path / "failures.csv"
    code, out, _ = cli.run(
        "job", "export", job_id, *SCOPE, "--kind", "failures", "--out", str(out_file)
    )
    assert code == 0, out
    assert "Saved 2 failures to failures.csv." in out
    assert "Record values are in the file only; none are printed." in out
    for value in ("Cy", "Di", "555-0102", "synthetic message"):
        assert value not in out
    text = out_file.read_text(encoding="utf-8")
    assert text.splitlines()[0] == "Input row,Name,Phone,Error code,Error message"
    assert "3,Cy,555-0102,REQUIRED_FIELD_MISSING,synthetic message" in text


def test_export_saves_the_successes_as_a_workbook_in_json(cli: Cli) -> None:
    job_id = cli.mixed()
    out_file = cli.setup.tmp_path / "successes.dat"
    result = cli.json(
        "job",
        "export",
        job_id,
        *SCOPE,
        "--kind",
        "successes",
        "--out",
        str(out_file),
        "--format",
        "xlsx",
    )["result"]
    assert result == {
        "kind": "successes",
        "format": "xlsx",
        "rows": 3,
        "parts": 0,
        "unknown": 0,
        "file": "successes.dat",
    }
    assert out_file.read_bytes()[:2] == b"PK"


def test_export_keeps_an_existing_file_unless_forced(cli: Cli) -> None:
    job_id = cli.mixed()
    out_file = cli.setup.tmp_path / "successes.csv"
    out_file.write_text("keep\n", encoding="utf-8")
    args = ("job", "export", job_id, *SCOPE, "--kind", "successes", "--out", str(out_file))
    doc = cli.json(*args, code=ExitCode.REFUSED)
    assert doc["message"] == "successes.csv already exists. Add --force to replace it."
    assert out_file.read_text(encoding="utf-8") == "keep\n"
    assert cli.json(*args, "--force")["result"]["rows"] == 3
    assert out_file.read_text(encoding="utf-8").startswith("Input row,Salesforce ID,Created")


def test_export_of_a_job_that_has_not_ended_is_refused(cli: Cli) -> None:
    job_id = cli.setup.start(JobApi.REST_COLLECTIONS)
    out_file = cli.setup.tmp_path / "f.csv"
    doc = cli.json(
        "job",
        "export",
        job_id,
        *SCOPE,
        "--kind",
        "failures",
        "--out",
        str(out_file),
        code=ExitCode.REFUSED,
    )
    assert doc["message"] == "You can save the results once the job finishes."
    assert not out_file.exists()


def test_export_of_a_clean_job_says_every_row_went_in(cli: Cli) -> None:
    job_id = cli.setup.collections_job(
        (committed(1), committed(2)), (committed(3), committed(4)), (committed(5),)
    )
    doc = cli.json(
        "job",
        "export",
        job_id,
        *SCOPE,
        "--kind",
        "failures",
        "--out",
        str(cli.setup.tmp_path / "f.csv"),
        code=ExitCode.REFUSED,
    )
    assert "Every row went in." in doc["message"]
