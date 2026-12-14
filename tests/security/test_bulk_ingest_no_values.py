"""INT-038, ENC-06: no record value from a Bulk ingest job reaches the log, an error text
or the job journal. Values stay in the restricted result files only."""

import io
import json
import logging
from collections.abc import Iterator, Sequence
from pathlib import Path

import pytest

import tests.plan_setup as plan_setup
from dataloaderpp.application.jobs import BulkIngestRun
from dataloaderpp.connectors.salesforce.bulk_ingest import BulkIngestClient
from dataloaderpp.connectors.salesforce.schema.client import HttpReply
from dataloaderpp.core.bulk_ingest import (
    IngestAccessDeniedError,
    IngestError,
    IngestInputError,
    IngestNoAnswerError,
    IngestPolicy,
    IngestRefusedError,
    IngestTarget,
    IngestUpload,
    check_upload,
)
from dataloaderpp.core.journal import ResultKind
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.infrastructure.workspace import STATE_FILE
from dataloaderpp.infrastructure.workspace.store import ARTIFACTS
from tests.unit.test_bulk_ingest_run import FIVE, REMOTE, RunSetup

VALUES = ("Zelda Quartermaine", "zelda@example.invalid", "555-0199")
TARGET = IngestTarget.from_properties(
    {
        "object": "Contact",
        "operation": "insert",
        "contentType": "CSV",
        "columnDelimiter": "COMMA",
        "lineEnding": "LF",
    }
)
ROW = f"{VALUES[0]},{VALUES[1]},{VALUES[2]}\n"
DATA = ("LastName,Email,Phone\n" + ROW * 5).encode()
UPLOAD = IngestUpload(lineage=(1, 2, 3, 4, 5), data=DATA)
SUCCESS = (
    '"sf__Id","sf__Created",LastName,Email,Phone\n' + f'"003000000000001AAA","true",{ROW}' * 4
).encode()
FAILED = (
    '"sf__Id","sf__Error",LastName,Email,Phone\n'
    + f'"","INVALID_EMAIL_ADDRESS:Email: {VALUES[1]}",{ROW}'
).encode()


def _job(state: str, **fields: object) -> HttpReply:
    return HttpReply(200, json.dumps({"id": REMOTE, "state": state} | fields).encode())


class Http:
    def __init__(self, *replies: HttpReply | BaseException) -> None:
        self.replies = list(replies)

    def send(
        self, method: str, path: str, body: bytes, *, headers: Sequence[tuple[str, str]]
    ) -> HttpReply:
        reply = self.replies.pop(0)
        if isinstance(reply, BaseException):
            raise reply
        return reply


@pytest.fixture
def stream_setup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[io.StringIO, RunSetup]]:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    stream = io.StringIO()
    logger = logging.getLogger("test.bulk_ingest.values")
    configure_logging(stream, Redactor(), logger=logger)
    made = RunSetup(tmp_path, logger)
    yield stream, made
    made.close()


def test_no_value_in_log_or_journal(stream_setup: tuple[io.StringIO, RunSetup]) -> None:
    stream, setup = stream_setup
    http = Http(
        _job("Open"),
        HttpReply(201, b""),
        _job("UploadComplete"),
        _job("JobComplete", numberRecordsProcessed=5, numberRecordsFailed=1),
        HttpReply(200, SUCCESS),
        HttpReply(200, FAILED),
        HttpReply(200, b"LastName,Email,Phone\n"),
    )
    run = BulkIngestRun(
        setup.jobs,
        setup.plans,
        BulkIngestClient(http, "62.0"),
        policy=IngestPolicy(first_poll_seconds=1, max_poll_seconds=1),
        sleep=lambda seconds: None,
        logger=setup.logger,
    )
    job_id = setup.start()
    result = run.run(setup.workspace.id, job_id, TARGET, UPLOAD, active_client=setup.client.id)
    assert (result.succeeded, result.failed) == (4, 1)
    state = (Path(setup.workspace.folder) / STATE_FILE).read_bytes()
    for value in VALUES:
        assert value.encode() not in state
        assert value not in stream.getvalue()
    failure = next(r for r in setup.record(job_id).results if r.kind is ResultKind.FAILURE)
    kept = (Path(setup.workspace.folder) / ARTIFACTS / failure.artifact_id).read_text("utf-8")
    assert VALUES[1] in kept


@pytest.mark.parametrize(
    "reply",
    [
        HttpReply(400, json.dumps([{"message": VALUES[0], "errorCode": "INVALIDJOB"}]).encode()),
        HttpReply(400, json.dumps([{"message": "x", "errorCode": VALUES[0]}]).encode()),
        HttpReply(403, VALUES[1].encode()),
        HttpReply(500, VALUES[2].encode()),
        HttpReply(200, VALUES[0].encode()),
        TimeoutError(VALUES[0]),
    ],
)
def test_client_errors_quote_nothing(reply: HttpReply | BaseException) -> None:
    client = BulkIngestClient(Http(reply), "62.0")
    with pytest.raises(
        (IngestRefusedError, IngestAccessDeniedError, IngestNoAnswerError)
    ) as caught:
        client.status(REMOTE)
    for value in VALUES:
        assert value not in str(caught.value)


@pytest.mark.parametrize(
    "data",
    [
        ("Id,Email\n" + f"003000000000001AAA,{VALUES[1]}\n").encode(),
        (f'LastName,Note\n{VALUES[0]},"{VALUES[1]}\n').encode(),
        (f"LastName\n{VALUES[0]}\r\n").encode(),
    ],
)
def test_upload_check_errors_quote_nothing(data: bytes) -> None:
    with pytest.raises(IngestInputError) as caught:
        check_upload(TARGET, IngestUpload(lineage=(1,), data=data))
    for value in VALUES:
        assert value not in str(caught.value)
    assert isinstance(caught.value, IngestError)
