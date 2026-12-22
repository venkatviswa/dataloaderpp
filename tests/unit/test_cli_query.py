"""INT-123: `dlpp query` (CLI-04, board 27). A plain run reads up to the row cap through
the REST query API and keeps the result as a workspace table; `--bulk` runs a Bulk 2.0
query job instead. Both are read only: no request here writes a record."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.main import main
from dataloaderpp.connectors.salesforce.schema.client import HttpReply
from tests.unit._reads_fakes import BASE, SOURCE_ORG, FakeOrgHttp, ReadOpener
from tests.unit._signin_fakes import ACCESS_TOKEN

OPENER = "dataloaderpp.bootstrap.default_session_opener"
UAT = "Acme/Core/UAT"
SCOPE = ["--workspace", "Q4", "--client", "Acme"]
SOQL = "SELECT Id, Name FROM Account"
JOB = "750SYNTH0000Q01AAA"
ROWS = [("001SYNTH000000A1", "Ashby Freight"), ("001SYNTH000000A2", "Bluefield Tooling")]


class QueryHttp(FakeOrgHttp):
    """The REST query answers plus one Bulk query job; records writes so tests can check
    that only the job's own create and abort were sent."""

    def __init__(self, total: int = 2) -> None:
        super().__init__()
        self.total = total
        self.writes: list[tuple[str, str, bytes]] = []

    def get(self, path: str) -> HttpReply:
        parts = urlsplit(path)
        if parts.path in (f"{BASE}/query/", f"{BASE}/queryAll/"):
            self.requests.append(("GET", path, ()))
            soql = parse_qs(parts.query)["q"][0]
            if "COUNT()" in soql:
                return _json({"totalSize": self.total, "done": True, "records": []})
            rows = ROWS if self.total <= len(ROWS) else _many(self.total)
            records = [{"attributes": {"type": "Account"}, "Id": i, "Name": n} for i, n in rows]
            return _json({"totalSize": self.total, "done": True, "records": records})
        if parts.path == f"{BASE}/jobs/query/{JOB}":
            self.requests.append(("GET", path, ()))
            return _json(_job("JobComplete", 2))
        if parts.path == f"{BASE}/jobs/query/{JOB}/results":
            self.requests.append(("GET", path, ()))
            body = b'"Id","Name"\n' + b"".join(f'"{i}","{n}"\n'.encode() for i, n in ROWS)
            headers = {"Sforce-Locator": "null", "Sforce-NumberOfRecords": "2"}
            return HttpReply(200, body, headers)
        return super().get(path)

    def post(self, path: str, body: bytes, *, content_type: str) -> HttpReply:
        self.writes.append(("POST", path, body))
        assert path == f"{BASE}/jobs/query"
        return _json(_job("UploadComplete", 0))

    def patch(self, path: str, body: bytes, *, content_type: str) -> HttpReply:
        self.writes.append(("PATCH", path, body))
        return _json(_job("Aborted", 0))


def _many(count: int) -> list[tuple[str, str]]:
    return [(f"001SYNTH{n:08d}", f"Synthetic {n}") for n in range(count)]


def _job(state: str, records: int) -> dict[str, Any]:
    return {"id": JOB, "state": state, "numberRecordsProcessed": records}


def _json(document: object) -> HttpReply:
    return HttpReply(200, json.dumps(document).encode())


@pytest.fixture
def opener(monkeypatch: pytest.MonkeyPatch) -> ReadOpener:
    fake = ReadOpener()
    fake.http["source-dev"] = QueryHttp()
    monkeypatch.setattr(OPENER, lambda environ, redactor: fake)
    return fake


@pytest.fixture
def env(tmp_path: Path, opener: ReadOpener, capsys: pytest.CaptureFixture[str]) -> dict[str, str]:
    environ = {"DLPP_DATA_DIR": str(tmp_path / "data")}
    steps = [
        ["client", "create", "Acme"],
        ["env", "create", "Acme", "Core", "UAT", "--type", "sandbox"],
        ["login", "Acme", "Core", "UAT", "--method", "sf-cli", "--alias", "source-dev",
         "--confirm-org", SOURCE_ORG],
        ["workspace", "create", "Q4", "--client", "Acme"],
    ]  # fmt: skip
    for step in steps:
        assert main(step, environ=environ) == 0, step
    capsys.readouterr()
    return environ


def _http(opener: ReadOpener) -> QueryHttp:
    found = opener.http["source-dev"]
    assert isinstance(found, QueryHttp)
    return found


def _run(
    env: dict[str, str], capsys: pytest.CaptureFixture[str], *args: str, code: int = 0
) -> dict[str, Any]:
    assert main(["--json", *args], environ=env) == code
    out = capsys.readouterr().out
    assert ACCESS_TOKEN not in out
    document: dict[str, Any] = json.loads(out)
    return document


def test_a_plain_query_keeps_its_rows_as_a_workspace_table(
    env: dict[str, str], opener: ReadOpener, capsys: pytest.CaptureFixture[str]
) -> None:
    result = _run(env, capsys, "query", SOQL, "--env", UAT, *SCOPE)["result"]
    assert result["run_as"] == "query"
    assert result["rows"] == 2
    assert result["table_id"]
    assert _http(opener).writes == []
    profiled = _run(env, capsys, "profile", result["table_id"], *SCOPE)
    assert profiled["result"]["rows"] == 2


def test_all_reads_deleted_records_and_out_writes_a_file(
    env: dict[str, str], opener: ReadOpener, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    out = tmp_path / "accounts.csv"
    result = _run(env, capsys, "query", SOQL, "--env", UAT, *SCOPE, "--all", "--out", str(out))
    assert result["result"]["file"] == str(out)
    assert out.read_text(encoding="utf-8").splitlines()[0] == "Id,Name"
    assert any("/queryAll/" in path for path in _http(opener).reads)


def test_a_capped_plain_query_points_at_bulk(
    env: dict[str, str], opener: ReadOpener, capsys: pytest.CaptureFixture[str]
) -> None:
    _http(opener).total = 50_001
    document = _run(env, capsys, "query", SOQL, "--env", UAT, *SCOPE, code=ExitCode.REFUSED)
    assert document["error"] == "soql_row_cap"
    assert "--bulk" in document["message"]


def test_bulk_runs_one_job_and_keeps_the_table(
    env: dict[str, str], opener: ReadOpener, capsys: pytest.CaptureFixture[str]
) -> None:
    result = _run(env, capsys, "query", SOQL, "--env", UAT, *SCOPE, "--bulk")["result"]
    assert result["run_as"] == "bulk"
    assert result["job_id"] == JOB
    assert result["rows"] == 2
    assert result["files"] == 1
    assert result["table_id"]
    writes = _http(opener).writes
    assert [(method, path) for method, path, _ in writes] == [("POST", f"{BASE}/jobs/query")]
    sent = json.loads(writes[0][2])
    assert sent["operation"] == "query"
    assert sent["query"] == SOQL


def test_bulk_text_output_matches_the_board(
    env: dict[str, str], capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    out = tmp_path / "accounts.csv"
    code = main(["query", SOQL, "--env", UAT, *SCOPE, "--bulk", "--out", str(out)], environ=env)
    assert code == 0
    printed = capsys.readouterr().out
    assert f"Bulk query {JOB}" in printed
    assert "done: 2 rows, 1 file" in printed
    assert f"wrote {out}" in printed


def test_bulk_refuses_what_it_cannot_run_before_any_job(
    env: dict[str, str], opener: ReadOpener, capsys: pytest.CaptureFixture[str]
) -> None:
    soql = "SELECT Name, COUNT(Id) FROM Account GROUP BY Name"
    document = _run(env, capsys, "query", soql, "--env", UAT, *SCOPE, "--bulk", code=ExitCode.USAGE)
    assert document["error"] == "soql_bulk_unsupported"
    assert _http(opener).writes == []


def test_bulk_all_asks_for_query_all(
    env: dict[str, str], opener: ReadOpener, capsys: pytest.CaptureFixture[str]
) -> None:
    _run(env, capsys, "query", SOQL, "--env", UAT, *SCOPE, "--bulk", "--all")
    assert json.loads(_http(opener).writes[0][2])["operation"] == "queryAll"


@pytest.mark.parametrize(
    ("soql", "error"),
    [
        ("UPDATE Account SET Name = 'x'", "soql_not_a_query"),
        ("FIND {Acme}", "soql_not_a_query"),
        ("SELECT Id FROM Account WHERE Name = 'a\x0bb'", "soql_input_invalid"),
        ("  ", "soql_input_invalid"),
    ],
)
@pytest.mark.parametrize("extra", [[], ["--bulk"]])
def test_a_bad_query_is_a_usage_error_before_signing_in(
    env: dict[str, str],
    opener: ReadOpener,
    capsys: pytest.CaptureFixture[str],
    soql: str,
    error: str,
    extra: list[str],
) -> None:
    """0.4.0 review: with or without --bulk, a query that isn't one SELECT exits 2 with the
    same error, before any sign-in, instead of 4 for --bulk."""
    signed_in = list(opener.targets)
    document = _run(env, capsys, "query", soql, "--env", UAT, *SCOPE, *extra, code=ExitCode.USAGE)
    assert document["error"] == error
    assert opener.targets == signed_in
    assert _http(opener).requests == []
    assert _http(opener).writes == []


@pytest.mark.parametrize("bulk", [[], ["--bulk"]])
@pytest.mark.parametrize("scope", [["--client", "Other"], ["--unassigned"]])
def test_a_query_refuses_a_workspace_of_another_client(
    env: dict[str, str],
    opener: ReadOpener,
    capsys: pytest.CaptureFixture[str],
    scope: list[str],
    bulk: list[str],
) -> None:
    """0.4.0 review (ENV-09): Acme's org is never read into another client's workspace,
    nor into an Unassigned one before it is assigned. Refused before any sign-in."""
    assert main(["client", "create", "Other"], environ=env) == 0
    if scope == ["--unassigned"]:
        assert main(["workspace", "create", "Theirs", "--unassigned"], environ=env) == 0
    else:
        assert main(["workspace", "create", "Theirs", "--client", "Other"], environ=env) == 0
    capsys.readouterr()
    signed_in = list(opener.targets)
    document = _run(
        env,
        capsys,
        "query", SOQL, "--env", UAT, "--workspace", "Theirs", *scope, *bulk,
        code=ExitCode.REFUSED,
    )  # fmt: skip
    assert document["error"] == "workspace_environment_mismatch"
    assert opener.targets == signed_in
    assert _http(opener).requests == []
    assert _http(opener).writes == []
    listed = _run(env, capsys, "workspace", "show", "Theirs", *scope)
    assert listed["ok"] is True
