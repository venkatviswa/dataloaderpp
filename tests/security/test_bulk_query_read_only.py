"""INT-039: the Bulk query adapter only creates, reads, aborts and deletes query jobs, and
nothing it raises quotes the SOQL or a value (§9.3). Synthetic only.

Board 44 (Venkat's yes, Dec 26): the one change the query side may make at Salesforce is
deleting its own ended job, and only the service's strict-workspace clean-up asks for it,
after the results are kept. No record is ever changed."""

import ast
import json
from pathlib import Path

import pytest

from dataloaderpp.connectors.salesforce.bulk_query import BulkQueryClient
from dataloaderpp.connectors.salesforce.schema.client import HttpReply
from dataloaderpp.core.bulk_query import QueryRequest, QueryResponseInvalidError
from dataloaderpp.core.errors import DataLoaderError

ROOT = Path(__file__).resolve().parents[2] / "src" / "dataloaderpp"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "bulk_query"
JOB_ID = "750R0000000zLfWIAU"
JOBS = "/services/data/v62.0/jobs/query"


class RecordingHttp:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def get(self, path: str) -> HttpReply:
        self.calls.append(("GET", path))
        if path.endswith("/results"):
            return HttpReply(
                200,
                (FIXTURES / "page-1.csv").read_bytes(),
                {"Sforce-Locator": "null", "Sforce-NumberOfRecords": "3"},
            )
        return HttpReply(200, (FIXTURES / "job-complete.json").read_bytes())

    def post(self, path: str, body: bytes, *, content_type: str) -> HttpReply:
        self.calls.append(("POST", path))
        return HttpReply(200, (FIXTURES / "job-created.json").read_bytes())

    def patch(self, path: str, body: bytes, *, content_type: str) -> HttpReply:
        self.calls.append(("PATCH", path))
        assert json.loads(body) == {"state": "Aborted"}
        return HttpReply(200, b"{}")

    def put(self, *args: object, **kwargs: object) -> HttpReply:
        raise AssertionError("PUT is never sent")

    def delete(self, path: str) -> HttpReply:
        self.calls.append(("DELETE", path))
        return HttpReply(204, b"")


def test_only_query_job_paths_and_methods() -> None:
    http = RecordingHttp()
    client = BulkQueryClient(http, "62.0")
    job = client.create(QueryRequest(soql="SELECT Id FROM Contact"))
    client.status(job.id)
    client.page(job.id, None, None)
    client.abort(job.id)
    client.delete(job.id)
    assert http.calls == [
        ("POST", JOBS),
        ("GET", f"{JOBS}/{JOB_ID}"),
        ("GET", f"{JOBS}/{JOB_ID}/results"),
        ("PATCH", f"{JOBS}/{JOB_ID}"),
        ("DELETE", f"{JOBS}/{JOB_ID}"),
    ]


def _http_calls_by_method(tree: ast.Module) -> dict[str, set[str]]:
    """For each method of the client, the ``self._http`` calls in it."""
    found: dict[str, set[str]] = {}
    for function in ast.walk(tree):
        if not isinstance(function, ast.FunctionDef):
            continue
        for node in ast.walk(function):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Attribute)
                and node.func.value.attr == "_http"
            ):
                found.setdefault(function.name, set()).add(node.func.attr)
    return found


def test_delete_is_sent_only_by_the_job_delete() -> None:
    tree = ast.parse((ROOT / "connectors" / "salesforce" / "bulk_query.py").read_text())
    senders = {name for name, calls in _http_calls_by_method(tree).items() if "delete" in calls}
    assert senders == {"delete"}


def test_only_the_strict_clean_up_after_the_results_asks_for_a_delete() -> None:
    source = (ROOT / "application" / "bulk_query" / "service.py").read_text()
    tree = ast.parse(source)
    askers = {
        function.name
        for function in ast.walk(tree)
        if isinstance(function, ast.FunctionDef)
        for node in ast.walk(function)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "delete"
    }
    assert askers == {"_clean_up"}
    clean_up = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "_clean_up"
    )
    first = clean_up.body[1] if isinstance(clean_up.body[0], ast.Expr) else clean_up.body[0]
    assert isinstance(first, ast.If)
    assert "strict" in ast.unparse(first.test)
    # The clean-up runs as the last step of run(), after the import has stored the table.
    run = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "run")
    returned = run.body[-1]
    assert isinstance(returned, ast.Return)
    assert "_clean_up" in ast.unparse(returned)
    assert source.index("import_csv_stream") < source.index("self._clean_up(")


@pytest.mark.parametrize("bad", ["750R0000000zLfWIAU/../../sobjects/Contact/003", "a b"])
def test_a_delete_reaches_no_path_but_a_query_jobs(bad: str) -> None:
    http = RecordingHttp()
    with pytest.raises(DataLoaderError):
        BulkQueryClient(http, "62.0").delete(bad)
    assert http.calls == []


def test_connector_source_sends_no_other_method() -> None:
    tree = ast.parse((ROOT / "connectors" / "salesforce" / "bulk_query.py").read_text())
    called = {
        node.func.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Attribute)
        and node.func.value.attr == "_http"
    }
    assert called == {"get", "post", "patch", "delete"}


@pytest.mark.parametrize(
    "body",
    [
        b'{"id": "750R0000000zLfWIAU", "state": "Secret Value"}',
        b'{"id": "Secret Value", "state": "InProgress"}',
        b"Secret Value",
    ],
)
def test_errors_never_quote_the_answer(body: bytes) -> None:
    class Bad(RecordingHttp):
        def get(self, path: str) -> HttpReply:
            return HttpReply(200, body)

    client = BulkQueryClient(Bad(), "62.0")
    with pytest.raises(QueryResponseInvalidError) as caught:
        client.status(JOB_ID)
    assert "Secret" not in str(caught.value)
    assert isinstance(caught.value, DataLoaderError)
