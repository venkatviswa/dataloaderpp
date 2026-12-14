"""INT-039: the Bulk query adapter only creates, reads and aborts query jobs, and nothing it
raises quotes the SOQL or a value (§9.3). Synthetic only."""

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

    def delete(self, *args: object, **kwargs: object) -> HttpReply:
        raise AssertionError("DELETE is never sent")


def test_only_query_job_paths_and_methods() -> None:
    http = RecordingHttp()
    client = BulkQueryClient(http, "62.0")
    job = client.create(QueryRequest(soql="SELECT Id FROM Contact"))
    client.status(job.id)
    client.page(job.id, None, None)
    client.abort(job.id)
    assert http.calls == [
        ("POST", JOBS),
        ("GET", f"{JOBS}/{JOB_ID}"),
        ("GET", f"{JOBS}/{JOB_ID}/results"),
        ("PATCH", f"{JOBS}/{JOB_ID}"),
    ]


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
    assert called == {"get", "post", "patch"}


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
