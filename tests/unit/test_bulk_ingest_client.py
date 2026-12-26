"""INT-038: BulkIngestClient contract tests over a fake transport (§9.3, LDS-08).

Answers are synthetic, in the shape Salesforce documents (tests/fixtures/bulk_ingest)."""

import json
import os
from collections.abc import Sequence
from pathlib import Path

import pytest

from dataloaderpp.connectors.salesforce.bulk_ingest import BulkIngestClient
from dataloaderpp.connectors.salesforce.schema.client import BinaryOut, HttpReply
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
from dataloaderpp.core.signin import (
    SalesforceAuthError,
    SalesforceReplyError,
    SalesforceReplyTooLargeError,
    SalesforceUnreachableError,
    SfCliSignInExpiredError,
)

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

    def download(self, path: str, out: BinaryOut, *, accept: str, max_bytes: int) -> HttpReply:
        """The transport's streamed download (INT-122): a 2xx body goes to ``out``."""
        self.calls.append(("GET", path, b"", {"Accept": accept}))
        reply = self.replies.pop(0)
        if isinstance(reply, BaseException):
            raise reply
        if not 200 <= reply.status < 300:
            return reply
        if len(reply.body) > max_bytes:
            out.write(reply.body[:max_bytes])
            raise SalesforceReplyTooLargeError("too large")
        out.write(reply.body)
        return HttpReply(reply.status, b"", reply.headers)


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


def test_delete_sends_delete_on_the_job_and_takes_204() -> None:
    client, http = _client(HttpReply(204, b""))
    client.delete(JOB_ID)
    assert http.calls[0][:3] == ("DELETE", f"{BASE}/{JOB_ID}", b"")


def test_delete_refused_carries_only_status_and_code() -> None:
    body = b'[{"errorCode":"INVALIDJOBSTATE","message":"Secret Value"}]'
    client, _ = _client(HttpReply(400, body))
    with pytest.raises(IngestRefusedError) as caught:
        client.delete(JOB_ID)
    assert "Secret" not in str(caught.value)


def test_delete_checks_the_job_id_first() -> None:
    client, http = _client()
    with pytest.raises(IngestInputError):
        client.delete("../../sobjects")
    assert http.calls == []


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
def test_results_are_read_as_sent(kind: ResultKind, suffix: str, tmp_path: Path) -> None:
    content = _fixture("success.csv")
    client, http = _client(HttpReply(200, content))
    dest = tmp_path / "result.csv"
    client.results(JOB_ID, kind, dest)
    assert dest.read_bytes() == content
    if os.name == "posix":  # owner-only modes are POSIX
        assert dest.stat().st_mode & 0o777 == 0o600
    method, path, _, headers = http.calls[0]
    assert (method, path) == ("GET", f"{BASE}/{JOB_ID}/{suffix}")
    assert headers["Accept"] == "text/csv"


def test_result_larger_than_the_limit_is_refused(tmp_path: Path) -> None:
    http = FakeHttp(HttpReply(200, b"x" * 11))
    client = BulkIngestClient(http, "62.0", max_result_bytes=10)
    dest = tmp_path / "result.csv"
    with pytest.raises(IngestResultTooLargeError):
        client.results(JOB_ID, ResultKind.SUCCESS, dest)
    assert not dest.exists()


@pytest.mark.parametrize(
    ("answer", "error"),
    [
        (HttpReply(404, b'[{"errorCode":"NOT_FOUND"}]'), IngestRefusedError),
        (HttpReply(500, b""), IngestNoAnswerError),
        (TimeoutError("timed out"), IngestNoAnswerError),
        (SalesforceReplyError("cut short"), IngestNoAnswerError),
        (SalesforceAuthError(), IngestAccessDeniedError),
    ],
)
def test_a_failed_result_download_leaves_no_file(
    answer: HttpReply | BaseException, error: type[Exception], tmp_path: Path
) -> None:
    client, _ = _client(answer)
    dest = tmp_path / "result.csv"
    with pytest.raises(error):
        client.results(JOB_ID, ResultKind.SUCCESS, dest)
    assert not dest.exists()


def test_result_file_streams_past_the_reply_cap(tmp_path: Path) -> None:
    """The 64 MiB reply cap no longer stops a result file: through the real transport an
    80 MB success file streams to disk whole (before INT-122 the client read it with one
    capped GET and failed)."""
    import ssl

    from dataloaderpp.connectors.salesforce.transport import SalesforceHttp
    from tests.unit._signin_fakes import INSTANCE_URL, FakeConnectionFactory, FakeTokens
    from tests.unit.test_transport_download import StreamReply

    header = b'"sf__Id","sf__Created","LastName"\r\n'
    row = b'"003000000000001AAA","true","Synthetic"\r\n'
    body = header + row * (80 * 1024 * 1024 // len(row))
    factory = FakeConnectionFactory([StreamReply(200, body)])  # type: ignore[list-item]
    transport = SalesforceHttp(
        INSTANCE_URL,
        FakeTokens(),
        ssl.create_default_context(),
        connection_factory=factory,
        environ={},
    )
    dest = tmp_path / "success.csv"
    BulkIngestClient(transport, "62.0").results(JOB_ID, ResultKind.SUCCESS, dest)
    assert dest.stat().st_size == len(body)


@pytest.mark.parametrize("job_id", ["001000000000001AAA", "750/../x", ""])
def test_job_id_checked_before_a_path(job_id: str) -> None:
    client, http = _client()
    for call in (client.status, client.close, client.abort):
        with pytest.raises(IngestInputError):
            call(job_id)
    with pytest.raises(IngestInputError):
        client.upload(job_id, b"a\n")
    with pytest.raises(IngestInputError):
        client.results(job_id, ResultKind.SUCCESS, Path("unused.csv"))
    assert http.calls == []
    assert not Path("unused.csv").exists()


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


def test_results_without_an_answer(tmp_path: Path) -> None:
    client, _ = _client(HttpReply(500, b""))
    with pytest.raises(IngestNoAnswerError):
        client.results(JOB_ID, ResultKind.FAILURE, tmp_path / "failed.csv")


def test_answer_too_long_to_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("dataloaderpp.connectors.salesforce.bulk_ingest.MAX_ANSWER_BYTES", 10)
    client, _ = _client(HttpReply(200, _fixture("job-open.json")))
    with pytest.raises(IngestNoAnswerError):
        client.status(JOB_ID)


class SendOnlyHttp:
    """A transport with no streamed download: the client keeps the old bounded read."""

    def __init__(self, reply: HttpReply) -> None:
        self.reply = reply

    def send(
        self, method: str, path: str, body: bytes, *, headers: Sequence[tuple[str, str]]
    ) -> HttpReply:
        return self.reply


def test_send_only_transport_still_writes_the_file(tmp_path: Path) -> None:
    dest = tmp_path / "success.csv"
    BulkIngestClient(SendOnlyHttp(HttpReply(200, b"sf__Id\n1\n")), "62.0").results(
        JOB_ID, ResultKind.SUCCESS, dest
    )
    assert dest.read_bytes() == b"sf__Id\n1\n"
    if os.name == "posix":  # owner-only modes are POSIX
        assert dest.stat().st_mode & 0o777 == 0o600


def test_send_only_transport_keeps_the_ceiling(tmp_path: Path) -> None:
    dest = tmp_path / "success.csv"
    client = BulkIngestClient(SendOnlyHttp(HttpReply(200, b"x" * 11)), "62.0", max_result_bytes=10)
    with pytest.raises(IngestResultTooLargeError):
        client.results(JOB_ID, ResultKind.SUCCESS, dest)
    assert not dest.exists()


# INT-124: why a job failed or ran slowly

DIAGNOSTIC_FIELDS = {
    "errorMessage": "InvalidBatch : Field name not found : Synthetic_Field__c",
    "retries": 12,
    "totalProcessingTime": 5000,
    "apiActiveProcessingTime": 3000,
    "apexProcessingTime": 2000,
    "jobType": "V2Ingest",
    "concurrencyMode": "Parallel",
}


def test_a_failed_job_keeps_salesforces_message_retries_and_times() -> None:
    client, _ = _client(HttpReply(200, _job("Failed", **DIAGNOSTIC_FIELDS)))
    found = client.status(JOB_ID).diagnostics
    assert found.error_message == DIAGNOSTIC_FIELDS["errorMessage"]
    assert (found.retries, found.total_processing_ms) == (12, 5000)
    assert (found.api_active_processing_ms, found.apex_processing_ms) == (3000, 2000)
    assert (found.job_type, found.concurrency_mode) == ("V2Ingest", "Parallel")


def test_fields_an_older_version_leaves_out_stay_blank_not_zero() -> None:
    client, _ = _client(HttpReply(200, _job("JobComplete", numberRecordsProcessed=2)))
    found = client.status(JOB_ID).diagnostics
    assert found.error_message is None
    assert found.retries is None
    assert found.total_processing_ms is None
    assert found.apex_processing_ms is None
    assert found.job_type is None


@pytest.mark.parametrize(
    "fields",
    [
        {"retries": "12", "totalProcessingTime": -1, "apexProcessingTime": True},
        {"jobType": "V2 Ingest; DROP", "concurrencyMode": 7, "errorMessage": "   "},
        {"errorMessage": ["not", "text"], "apiActiveProcessingTime": 1.5},
    ],
)
def test_odd_diagnostic_values_are_read_as_not_said(fields: dict[str, object]) -> None:
    client, _ = _client(HttpReply(200, _job("Failed", **fields)))
    found = client.status(JOB_ID).diagnostics
    assert all(
        value is None
        for value in (
            found.error_message,
            found.retries,
            found.total_processing_ms,
            found.api_active_processing_ms,
            found.apex_processing_ms,
            found.job_type,
            found.concurrency_mode,
        )
    )


def test_a_long_message_is_cut_and_control_characters_dropped() -> None:
    message = "Bad\x00 row\n" + "x" * 10_000
    client, _ = _client(HttpReply(200, _job("Failed", errorMessage=message)))
    kept = client.status(JOB_ID).diagnostics.error_message
    assert kept is not None
    assert kept.startswith("Bad row x")
    assert "\x00" not in kept
    assert len(kept) <= 2000


def test_the_message_is_not_in_the_jobs_repr() -> None:
    client, _ = _client(HttpReply(200, _job("Failed", **DIAGNOSTIC_FIELDS)))
    job = client.status(JOB_ID)
    assert "Synthetic_Field__c" not in repr(job)
    assert "Synthetic_Field__c" not in str(job)


@pytest.mark.parametrize(
    "error",
    [SalesforceAuthError(), SfCliSignInExpiredError()],
    ids=["refused", "cli-expired"],
)
def test_a_refused_token_refresh_is_access_denied_not_a_crash(error: Exception) -> None:
    """Review, Dec 22: the transport raises SalesforceAuthError when the refresh after a
    401 fails; the run expects the sink's own access-denied error."""
    client, _ = _client(error)
    with pytest.raises(IngestAccessDeniedError) as caught:
        client.status(JOB_ID)
    assert caught.value.status == 401


@pytest.mark.parametrize(
    "error",
    [SalesforceReplyError("too large"), SalesforceUnreachableError("bad proxy")],
    ids=["reply", "unreachable"],
)
def test_a_transport_error_on_a_request_is_no_answer(error: Exception) -> None:
    client, _ = _client(error)
    with pytest.raises(IngestNoAnswerError):
        client.status(JOB_ID)
