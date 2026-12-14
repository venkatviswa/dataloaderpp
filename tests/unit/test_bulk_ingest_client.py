"""INT-038: BulkIngestClient contract tests over a fake transport (§9.3, LDS-08).

Answers are synthetic, in the shape Salesforce documents (tests/fixtures/bulk_ingest)."""

import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from dataloaderpp.connectors.salesforce.bulk_ingest import BulkIngestClient
from dataloaderpp.connectors.salesforce.schema.client import HttpReply
from dataloaderpp.core.bulk_ingest import (
    IngestAccessDeniedError,
    IngestInputError,
    IngestJobState,
    IngestNoAnswerError,
    IngestRefusedError,
    IngestResultTooLargeError,
    IngestTarget,
)
from dataloaderpp.core.journal import ResultKind
from dataloaderpp.core.schema import UnsupportedApiVersionError

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "bulk_ingest"
JOB_ID = "7505g00000ABCDEAAA"
BASE = "/services/data/v62.0/jobs/ingest"
TARGET = IngestTarget.from_properties(
    {
        "object": "Contact",
        "operation": "upsert",
        "externalIdFieldName": "Ext_Id__c",
        "contentType": "CSV",
        "columnDelimiter": "PIPE",
        "lineEnding": "CRLF",
    }
)


class FakeHttp:
    def __init__(self, *replies: HttpReply | BaseException) -> None:
        self.replies = list(replies)
        self.calls: list[tuple[str, str, bytes, dict[str, str]]] = []

    def send(
        self, method: str, path: str, body: bytes, *, headers: Sequence[tuple[str, str]]
    ) -> HttpReply:
        self.calls.append((method, path, body, dict(headers)))
        reply = self.replies.pop(0)
        if isinstance(reply, BaseException):
            raise reply
        return reply


def _fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def _job(state: str, **fields: object) -> bytes:
    return json.dumps({"id": JOB_ID, "state": state} | fields).encode()


def _client(*replies: HttpReply | BaseException) -> tuple[BulkIngestClient, FakeHttp]:
    http = FakeHttp(*replies)
    return BulkIngestClient(http, "62.0"), http


def test_create_posts_the_job_properties() -> None:
    client, http = _client(HttpReply(200, _fixture("job-open.json")))
    job = client.create(TARGET)
    assert (job.id, job.state) == (JOB_ID, IngestJobState.OPEN)
    method, path, body, headers = http.calls[0]
    assert (method, path) == ("POST", BASE)
    assert json.loads(body) == TARGET.properties()
    assert headers["Content-Type"] == "application/json"


def test_create_must_return_an_open_job() -> None:
    client, _ = _client(HttpReply(200, _job("InProgress")))
    with pytest.raises(IngestNoAnswerError):
        client.create(TARGET)


def test_upload_puts_the_csv() -> None:
    client, http = _client(HttpReply(201, b""))
    client.upload(JOB_ID, b"Ext_Id__c|LastName\r\nE1|Ann\r\n")
    method, path, body, headers = http.calls[0]
    assert (method, path, body) == (
        "PUT",
        f"{BASE}/{JOB_ID}/batches",
        b"Ext_Id__c|LastName\r\nE1|Ann\r\n",
    )
    assert headers["Content-Type"] == "text/csv"


@pytest.mark.parametrize(("call", "state"), [("close", "UploadComplete"), ("abort", "Aborted")])
def test_close_and_abort_patch_the_state(call: str, state: str) -> None:
    client, http = _client(HttpReply(200, _job(state)))
    job = getattr(client, call)(JOB_ID)
    assert job.state.value == state
    method, path, body, _ = http.calls[0]
    assert (method, path, json.loads(body)) == ("PATCH", f"{BASE}/{JOB_ID}", {"state": state})


def test_status_reads_the_counts() -> None:
    client, http = _client(HttpReply(200, _fixture("job-complete.json")))
    job = client.status(JOB_ID)
    assert (job.state, job.processed, job.failed) == (IngestJobState.JOB_COMPLETE, 5, 1)
    assert http.calls[0][:3] == ("GET", f"{BASE}/{JOB_ID}", b"")


@pytest.mark.parametrize(
    ("kind", "suffix"),
    [
        (ResultKind.SUCCESS, "successfulResults/"),
        (ResultKind.FAILURE, "failedResults/"),
        (ResultKind.UNPROCESSED, "unprocessedrecords/"),
    ],
)
def test_results_are_read_as_sent(kind: ResultKind, suffix: str) -> None:
    content = _fixture("success.csv")
    client, http = _client(HttpReply(200, content))
    assert client.results(JOB_ID, kind) == content
    method, path, _, headers = http.calls[0]
    assert (method, path) == ("GET", f"{BASE}/{JOB_ID}/{suffix}")
    assert headers["Accept"] == "text/csv"


def test_result_larger_than_the_limit_is_refused() -> None:
    http = FakeHttp(HttpReply(200, b"x" * 11))
    client = BulkIngestClient(http, "62.0", max_result_bytes=10)
    with pytest.raises(IngestResultTooLargeError):
        client.results(JOB_ID, ResultKind.SUCCESS)


@pytest.mark.parametrize("job_id", ["001000000000001AAA", "750/../x", ""])
def test_job_id_checked_before_a_path(job_id: str) -> None:
    client, http = _client()
    for call in (client.status, client.close, client.abort):
        with pytest.raises(IngestInputError):
            call(job_id)
    with pytest.raises(IngestInputError):
        client.upload(job_id, b"a\n")
    with pytest.raises(IngestInputError):
        client.results(job_id, ResultKind.SUCCESS)
    assert http.calls == []


def test_old_api_version_refused() -> None:
    with pytest.raises(UnsupportedApiVersionError):
        BulkIngestClient(FakeHttp(), "59.0")


def test_refusal_carries_only_status_and_code() -> None:
    body = json.dumps([{"errorCode": "INVALIDJOB", "message": "Synthetic__c not found"}]).encode()
    client, _ = _client(HttpReply(400, body))
    with pytest.raises(IngestRefusedError) as caught:
        client.create(TARGET)
    assert (caught.value.status, caught.value.error_code) == (400, "INVALIDJOB")
    assert "Synthetic__c" not in caught.value.message


@pytest.mark.parametrize("body", [b"", b"<html>", b'{"errorCode":"lower"}'])
def test_refusal_without_a_readable_code(body: bytes) -> None:
    client, _ = _client(HttpReply(409, body))
    with pytest.raises(IngestRefusedError) as caught:
        client.close(JOB_ID)
    assert caught.value.error_code is None


@pytest.mark.parametrize("status", [401, 403])
def test_access_denied(status: int) -> None:
    client, _ = _client(HttpReply(status, b""))
    with pytest.raises(IngestAccessDeniedError) as caught:
        client.status(JOB_ID)
    assert caught.value.status == status


@pytest.mark.parametrize(
    "reply",
    [
        TimeoutError("timed out"),
        ConnectionResetError("reset"),
        HttpReply(500, b""),
        HttpReply(503, b"busy"),
        HttpReply(302, b""),
        HttpReply(200, b"not json"),
        HttpReply(200, b"[]"),
        HttpReply(200, _job("Sleeping")),
        HttpReply(200, json.dumps({"id": "bad", "state": "Open"}).encode()),
        HttpReply(200, _job("JobComplete", numberRecordsProcessed="5")),
        HttpReply(200, _job("JobComplete", numberRecordsProcessed=True)),
        HttpReply(200, _job("JobComplete", numberRecordsProcessed=1, numberRecordsFailed=3)),
    ],
    ids=lambda reply: (
        type(reply).__name__ if isinstance(reply, BaseException) else str(reply.status)
    ),
)
def test_no_usable_answer(reply: HttpReply | BaseException) -> None:
    client, http = _client(reply)
    with pytest.raises(IngestNoAnswerError):
        client.status(JOB_ID)
    assert len(http.calls) == 1


def test_upload_without_an_answer_is_never_retried() -> None:
    client, http = _client(TimeoutError("timed out"), HttpReply(201, b""))
    with pytest.raises(IngestNoAnswerError):
        client.upload(JOB_ID, b"a\n")
    assert len(http.calls) == 1


def test_results_without_an_answer() -> None:
    client, _ = _client(HttpReply(500, b""))
    with pytest.raises(IngestNoAnswerError):
        client.results(JOB_ID, ResultKind.FAILURE)


def test_answer_too_long_to_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("dataloaderpp.connectors.salesforce.bulk_ingest.MAX_ANSWER_BYTES", 10)
    client, _ = _client(HttpReply(200, _fixture("job-open.json")))
    with pytest.raises(IngestNoAnswerError):
        client.status(JOB_ID)
