"""INT-039: BulkQueryClient over a fake transport (§9.3). Synthetic only."""

import json
from pathlib import Path

import pytest

from dataloaderpp.connectors.salesforce.bulk_query import BulkQueryClient
from dataloaderpp.connectors.salesforce.schema.client import HttpReply
from dataloaderpp.core.bulk_query import (
    QueryAccessDeniedError,
    QueryFetchError,
    QueryInputError,
    QueryJobState,
    QueryOperation,
    QueryRefusedError,
    QueryRequest,
    QueryResponseInvalidError,
)
from dataloaderpp.core.schema import UnsupportedApiVersionError

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "bulk_query"
JOB_ID = "750R0000000zLfWIAU"
BASE = "/services/data/v62.0/jobs/query"


class FakeHttp:
    def __init__(self, replies: dict[tuple[str, str], HttpReply]) -> None:
        self.replies = replies
        self.calls: list[tuple[str, str, bytes | None, str | None]] = []

    def _reply(self, method: str, path: str) -> HttpReply:
        return self.replies[(method, path)]

    def get(self, path: str) -> HttpReply:
        self.calls.append(("GET", path, None, None))
        return self._reply("GET", path)

    def post(self, path: str, body: bytes, *, content_type: str) -> HttpReply:
        self.calls.append(("POST", path, body, content_type))
        return self._reply("POST", path)

    def patch(self, path: str, body: bytes, *, content_type: str) -> HttpReply:
        self.calls.append(("PATCH", path, body, content_type))
        return self._reply("PATCH", path)


def _fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def _client(replies: dict[tuple[str, str], HttpReply]) -> tuple[BulkQueryClient, FakeHttp]:
    http = FakeHttp(replies)
    return BulkQueryClient(http, "62.0"), http


def test_create_posts_the_job() -> None:
    client, http = _client({("POST", BASE): HttpReply(200, _fixture("job-created.json"))})
    job = client.create(
        QueryRequest(soql="SELECT Id FROM Contact", operation=QueryOperation.QUERY_ALL)
    )
    assert job.id == JOB_ID
    assert job.state is QueryJobState.UPLOAD_COMPLETE
    method, path, body, content_type = http.calls[0]
    assert (method, path, content_type) == ("POST", BASE, "application/json")
    assert json.loads(body or b"") == {
        "operation": "queryAll",
        "query": "SELECT Id FROM Contact",
        "contentType": "CSV",
        "columnDelimiter": "COMMA",
        "lineEnding": "LF",
    }


def test_status_reads_state_and_records() -> None:
    client, http = _client(
        {("GET", f"{BASE}/{JOB_ID}"): HttpReply(200, _fixture("job-complete.json"))}
    )
    job = client.status(JOB_ID)
    assert job.state is QueryJobState.JOB_COMPLETE
    assert job.records_processed == 5
    assert http.calls == [("GET", f"{BASE}/{JOB_ID}", None, None)]


def test_pages_follow_the_locator() -> None:
    first = f"{BASE}/{JOB_ID}/results?maxRecords=3"
    second = f"{BASE}/{JOB_ID}/results?locator=Mw&maxRecords=3"
    client, _ = _client(
        {
            ("GET", first): HttpReply(
                200,
                _fixture("page-1.csv"),
                {"Sforce-Locator": "Mw", "Sforce-NumberOfRecords": "3"},
            ),
            ("GET", second): HttpReply(
                200,
                _fixture("page-2.csv"),
                {"sforce-locator": "null", "sforce-numberofrecords": "2"},
            ),
        }
    )
    page = client.page(JOB_ID, None, 3)
    assert (page.locator, page.records) == ("Mw", 3)
    assert page.body == _fixture("page-1.csv")
    last = client.page(JOB_ID, "Mw", 3)
    assert last.locator is None
    assert last.records == 2


def test_page_without_page_size_has_no_query_string() -> None:
    path = f"{BASE}/{JOB_ID}/results"
    client, _ = _client(
        {
            ("GET", path): HttpReply(
                200, b"", {"Sforce-Locator": "null", "Sforce-NumberOfRecords": "0"}
            )
        }
    )
    page = client.page(JOB_ID, None, None)
    assert (page.body, page.locator, page.records) == (b"", None, 0)


def test_abort_patches_the_state() -> None:
    client, http = _client(
        {("PATCH", f"{BASE}/{JOB_ID}"): HttpReply(200, b'{"id": "x", "state": "Aborted"}')}
    )
    client.abort(JOB_ID)
    method, path, body, content_type = http.calls[0]
    assert (method, path, content_type) == ("PATCH", f"{BASE}/{JOB_ID}", "application/json")
    assert json.loads(body or b"") == {"state": "Aborted"}


@pytest.mark.parametrize("bad", ["001R0000000zLfWIAU", "750R0000000zLfWIAU/../x", ""])
def test_bad_job_ids_never_reach_a_path(bad: str) -> None:
    client, http = _client({})
    with pytest.raises(QueryInputError):
        client.status(bad)
    with pytest.raises(QueryInputError):
        client.page(bad, None, None)
    with pytest.raises(QueryInputError):
        client.abort(bad)
    assert http.calls == []


def test_bad_locator_never_reaches_a_path() -> None:
    client, http = _client({})
    with pytest.raises(QueryInputError):
        client.page(JOB_ID, "a&maxRecords=9", None)
    assert http.calls == []


def test_old_api_version_is_refused() -> None:
    with pytest.raises(UnsupportedApiVersionError):
        BulkQueryClient(FakeHttp({}), "59.0")


def test_refusal_names_the_salesforce_error_code_only() -> None:
    body = json.dumps(
        [{"errorCode": "MALFORMED_QUERY", "message": "unexpected token: 'Secret Value'"}]
    ).encode()
    client, _ = _client({("POST", BASE): HttpReply(400, body)})
    with pytest.raises(QueryRefusedError) as caught:
        client.create(QueryRequest(soql="SELECT Id FROM Contact WHERE Name = 'Secret Value'"))
    text = str(caught.value)
    assert "MALFORMED_QUERY" in text
    assert "Secret Value" not in text
    assert caught.value.error_code == "MALFORMED_QUERY"


def test_refusal_with_an_odd_body_has_no_code() -> None:
    client, _ = _client({("POST", BASE): HttpReply(400, b"<html>oops Secret</html>")})
    with pytest.raises(QueryRefusedError) as caught:
        client.create(QueryRequest(soql="SELECT Id FROM Contact"))
    assert caught.value.error_code is None
    assert "Secret" not in str(caught.value)


@pytest.mark.parametrize("status", [401, 403])
def test_access_denied(status: int) -> None:
    client, _ = _client({("GET", f"{BASE}/{JOB_ID}"): HttpReply(status, b"Secret")})
    with pytest.raises(QueryAccessDeniedError):
        client.status(JOB_ID)


def test_server_errors_are_fetch_errors() -> None:
    client, _ = _client({("GET", f"{BASE}/{JOB_ID}"): HttpReply(503, b"Secret")})
    with pytest.raises(QueryFetchError) as caught:
        client.status(JOB_ID)
    assert "503" in str(caught.value)
    assert "Secret" not in str(caught.value)


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        b"[]",
        b'{"id": "750R0000000zLfWIAU"}',
        b'{"id": "750R0000000zLfWIAU", "state": "Sleeping"}',
        b'{"id": "001R0000000zLfWIAU", "state": "InProgress"}',
        b'{"id": "750R0000000zLfWIAU", "state": "InProgress", "numberRecordsProcessed": -1}',
        b'{"id": "750R0000000zLfWIAU", "state": "InProgress", "numberRecordsProcessed": "5"}',
    ],
)
def test_malformed_status_is_refused_without_quoting(body: bytes) -> None:
    client, _ = _client({("GET", f"{BASE}/{JOB_ID}"): HttpReply(200, body)})
    with pytest.raises(QueryResponseInvalidError) as caught:
        client.status(JOB_ID)
    assert "Sleeping" not in str(caught.value)


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Sforce-Locator": "null"},
        {"Sforce-Locator": "null", "Sforce-NumberOfRecords": "many"},
        {"Sforce-Locator": "bad/locator", "Sforce-NumberOfRecords": "1"},
        {"Sforce-Locator": "null", "Sforce-NumberOfRecords": "-1"},
    ],
)
def test_malformed_page_headers_are_refused(headers: dict[str, str]) -> None:
    path = f"{BASE}/{JOB_ID}/results"
    client, _ = _client({("GET", path): HttpReply(200, b"Id\n1\n", headers)})
    with pytest.raises(QueryResponseInvalidError):
        client.page(JOB_ID, None, None)


def test_oversized_page_is_refused() -> None:
    path = f"{BASE}/{JOB_ID}/results"
    client = BulkQueryClient(
        FakeHttp(
            {
                ("GET", path): HttpReply(
                    200, b"x" * 101, {"Sforce-Locator": "null", "Sforce-NumberOfRecords": "1"}
                )
            }
        ),
        "62.0",
        max_page_bytes=100,
    )
    with pytest.raises(QueryResponseInvalidError):
        client.page(JOB_ID, None, None)


def test_a_failed_query_job_keeps_salesforces_message_retries_and_time() -> None:
    body = json.dumps(
        {
            "id": JOB_ID,
            "state": "Failed",
            "numberRecordsProcessed": 0,
            "errorMessage": "Query timed out on the server",
            "retries": 3,
            "totalProcessingTime": 120000,
        }
    ).encode()
    client, _ = _client({("GET", f"{BASE}/{JOB_ID}"): HttpReply(200, body)})
    found = client.status(JOB_ID).diagnostics
    assert found.error_message == "Query timed out on the server"
    assert (found.retries, found.total_processing_ms) == (3, 120000)
    assert found.apex_processing_ms is None


def test_a_complete_query_job_reads_zero_retries_as_zero() -> None:
    client, _ = _client(
        {("GET", f"{BASE}/{JOB_ID}"): HttpReply(200, _fixture("job-complete.json"))}
    )
    found = client.status(JOB_ID).diagnostics
    assert (found.error_message, found.retries, found.total_processing_ms) == (None, 0, 334)
    assert (found.job_type, found.concurrency_mode) == ("V2Query", "Parallel")


# Board 44: deleting an ended job (strict privacy workspaces)


class DeletingHttp(FakeHttp):
    def delete(self, path: str) -> HttpReply:
        self.calls.append(("DELETE", path, None, None))
        return self._reply("DELETE", path)


def test_delete_removes_the_job() -> None:
    http = DeletingHttp({("DELETE", f"{BASE}/{JOB_ID}"): HttpReply(204, b"")})
    BulkQueryClient(http, "62.0").delete(JOB_ID)
    assert http.calls == [("DELETE", f"{BASE}/{JOB_ID}", None, None)]


def test_a_refused_delete_names_the_error_code_only() -> None:
    refusal = b'[{"errorCode": "INVALIDJOBSTATE", "message": "Secret Value"}]'
    http = DeletingHttp({("DELETE", f"{BASE}/{JOB_ID}"): HttpReply(400, refusal)})
    with pytest.raises(QueryRefusedError) as caught:
        BulkQueryClient(http, "62.0").delete(JOB_ID)
    assert caught.value.error_code == "INVALIDJOBSTATE"
    assert "Secret" not in caught.value.message


def test_a_transport_without_delete_says_so() -> None:
    client, http = _client({})
    with pytest.raises(QueryFetchError):
        client.delete(JOB_ID)
    assert http.calls == []
