"""INT-037, ENC-06: no record value or Salesforce message from a Collections write reaches
the log, an error text or the job journal. Messages are kept only in the result files."""

import io
import json
import logging
from collections.abc import Iterator, Sequence
from pathlib import Path

import pytest

import tests.plan_setup as plan_setup
from dataloaderpp.application.jobs import CollectionsRun
from dataloaderpp.connectors.salesforce.collections import CollectionsClient
from dataloaderpp.connectors.salesforce.schema.client import HttpReply
from dataloaderpp.core.collections import (
    CollectionsAccessDeniedError,
    CollectionsInputError,
    CollectionsOutcomeUnknownError,
    CollectionsRefusedError,
    CollectionsRequest,
    CollectionsTarget,
)
from dataloaderpp.core.models import Operation
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.infrastructure.workspace import STATE_FILE
from dataloaderpp.infrastructure.workspace.store import ARTIFACTS
from tests.unit.test_collections_run import FIVE, RunSetup

VALUES = ("Zelda Quartermaine", "zelda@example.invalid", "555-0199")
TARGET = CollectionsTarget(object="Contact", operation=Operation.INSERT, all_or_none=False)


def _body(rows: Sequence[int]) -> bytes:
    records = [
        {
            "attributes": {"type": "Contact"},
            "LastName": VALUES[0],
            "Email": VALUES[1],
            "Phone": VALUES[2],
        }
        for _ in rows
    ]
    return json.dumps({"allOrNone": False, "records": records}).encode()


def _request(rows: Sequence[int]) -> CollectionsRequest:
    return CollectionsRequest(lineage=tuple(rows), body=_body(rows))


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


FAILED_ANSWER = json.dumps(
    [
        {"id": "003000000000001AAA", "success": True, "errors": []},
        {
            "success": False,
            "errors": [
                {
                    "statusCode": "DUPLICATE_VALUE",
                    "message": f"duplicate value found: Email duplicates {VALUES[1]}",
                    "fields": ["Email"],
                }
            ],
        },
    ]
).encode()


@pytest.fixture
def stream_setup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[io.StringIO, RunSetup]]:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    stream = io.StringIO()
    logger = logging.getLogger("test.collections.values")
    configure_logging(stream, Redactor(), logger=logger)
    made = RunSetup(tmp_path, logger)
    yield stream, made
    made.close()


def test_no_value_in_log_or_journal(stream_setup: tuple[io.StringIO, RunSetup]) -> None:
    stream, setup = stream_setup
    http = Http(HttpReply(200, FAILED_ANSWER), TimeoutError(VALUES[0]))
    run = CollectionsRun(
        setup.jobs, setup.plans, CollectionsClient(http, "62.0"), logger=setup.logger
    )
    job_id = setup.start()
    requests = (_request((1, 2)), _request((3, 4)), _request((5,)))
    run.run(setup.workspace.id, job_id, TARGET, requests, active_client=setup.client.id)
    state = (Path(setup.workspace.folder) / STATE_FILE).read_bytes()
    for value in VALUES:
        assert value.encode() not in state
        assert value not in stream.getvalue()
    failure = next(r for r in setup.record(job_id).results if r.kind.value == "failure")
    kept = (Path(setup.workspace.folder) / ARTIFACTS / failure.artifact_id).read_text("utf-8")
    assert VALUES[1] in kept


@pytest.mark.parametrize(
    "reply",
    [
        HttpReply(400, json.dumps([{"message": VALUES[0], "errorCode": "INVALID_FIELD"}]).encode()),
        HttpReply(401, VALUES[1].encode()),
        HttpReply(500, VALUES[2].encode()),
        HttpReply(200, VALUES[0].encode()),
        TimeoutError(VALUES[0]),
    ],
)
def test_client_errors_quote_nothing(reply: HttpReply | BaseException) -> None:
    client = CollectionsClient(Http(reply), "62.0")
    with pytest.raises(
        (CollectionsRefusedError, CollectionsAccessDeniedError, CollectionsOutcomeUnknownError)
    ) as caught:
        client.send(TARGET, _request((1,)))
    for value in VALUES:
        assert value not in str(caught.value)


def test_body_check_errors_quote_nothing() -> None:
    client = CollectionsClient(Http(), "62.0")
    other = CollectionsTarget(object="Lead", operation=Operation.INSERT, all_or_none=False)
    with pytest.raises(CollectionsInputError) as caught:
        client.send(other, _request((1,)))
    for value in VALUES:
        assert value not in str(caught.value)
