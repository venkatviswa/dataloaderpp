"""INT-037: CollectionsClient contract tests over a fake transport (§9.3, LDS-02, LDS-05).

Answers are synthetic, in the shape Salesforce documents (tests/fixtures/collections)."""

import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from dataloaderpp.connectors.salesforce.collections import CollectionsClient, parse_answer
from dataloaderpp.connectors.salesforce.schema.client import HttpReply
from dataloaderpp.core.collections import (
    CollectionsAccessDeniedError,
    CollectionsInputError,
    CollectionsOutcomeUnknownError,
    CollectionsRefusedError,
    CollectionsRequest,
    CollectionsTarget,
    RecordStatus,
)
from dataloaderpp.core.models import Operation
from dataloaderpp.core.schema import UnsupportedApiVersionError
from dataloaderpp.core.signin import (
    SalesforceAuthError,
    SalesforceReplyError,
    SalesforceUnreachableError,
    SfCliSignInExpiredError,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "collections"
BASE = "/services/data/v62.0/composite/sobjects"
ID = "003000000000{:03d}AAA"


class FakeHttp:
    """Answers each call with the next reply, or raises it when it is an exception."""

    def __init__(self, *replies: HttpReply | BaseException) -> None:
        self.replies = list(replies)
        self.calls: list[tuple[str, str, bytes, tuple[tuple[str, str], ...]]] = []

    def send(
        self, method: str, path: str, body: bytes, *, headers: Sequence[tuple[str, str]]
    ) -> HttpReply:
        self.calls.append((method, path, body, tuple(headers)))
        reply = self.replies.pop(0)
        if isinstance(reply, BaseException):
            raise reply
        return reply


def _fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def _target(operation: Operation = Operation.INSERT, **changes: object) -> CollectionsTarget:
    data: dict[str, object] = {
        "object": "Contact",
        "operation": operation,
        "all_or_none": False,
        "external_id_field": "Ext_Id__c" if operation is Operation.UPSERT else None,
    }
    return CollectionsTarget.model_validate(data | changes)


def _record(operation: Operation, n: int, **fields: object) -> dict[str, object]:
    record: dict[str, object] = {"attributes": {"type": "Contact"}, "LastName": f"Person {n}"}
    if operation is Operation.UPDATE:
        record["Id"] = ID.format(n)
    if operation is Operation.UPSERT:
        record["Ext_Id__c"] = f"EXT-{n}"
    return record | fields


def _request(
    operation: Operation = Operation.INSERT,
    rows: Sequence[int] = (1, 2, 3),
    *,
    all_or_none: bool = False,
    records: list[dict[str, object]] | None = None,
) -> CollectionsRequest:
    body = {
        "allOrNone": all_or_none,
        "records": records if records is not None else [_record(operation, n) for n in rows],
    }
    return CollectionsRequest(lineage=tuple(rows), body=json.dumps(body).encode())


def _client(*replies: HttpReply | BaseException) -> tuple[CollectionsClient, FakeHttp]:
    http = FakeHttp(*replies)
    return CollectionsClient(http, "62.0"), http


# Requests: method, path, headers, body sent as given


@pytest.mark.parametrize(
    ("operation", "method", "path"),
    [
        (Operation.INSERT, "POST", BASE),
        (Operation.UPDATE, "PATCH", BASE),
        (Operation.UPSERT, "PATCH", f"{BASE}/Contact/Ext_Id__c"),
    ],
)
def test_method_and_path_per_operation(operation: Operation, method: str, path: str) -> None:
    answer = json.dumps(
        [{"id": ID.format(n), "success": True, "errors": []} for n in (1, 2)]
    ).encode()
    client, http = _client(HttpReply(200, answer))
    request = _request(operation, (1, 2))
    client.send(_target(operation), request)
    sent_method, sent_path, body, headers = http.calls[0]
    assert (sent_method, sent_path, body) == (method, path, request.body)
    assert headers[:2] == (("Content-Type", "application/json"), ("Accept", "application/json"))


def test_target_headers_go_with_the_request() -> None:
    headers = (("Sforce-Auto-Assign", "FALSE"),)
    client, http = _client(HttpReply(200, _fixture("insert-partial.json")))
    client.send(_target(headers=headers), _request())
    assert http.calls[0][3][2:] == headers


def test_old_api_version_refused() -> None:
    with pytest.raises(UnsupportedApiVersionError):
        CollectionsClient(FakeHttp(), "59.0")


# Body checks before anything is sent


@pytest.mark.parametrize(
    ("operation", "request_"),
    [
        (Operation.INSERT, CollectionsRequest(lineage=(1,), body=b"not json")),
        (Operation.INSERT, CollectionsRequest(lineage=(1,), body=b'{"records":[]}')),
        (Operation.INSERT, _request(rows=(1, 2), records=[_record(Operation.INSERT, 1)])),
        (Operation.INSERT, _request(all_or_none=True)),
        (Operation.INSERT, _request(rows=(1,), records=[{"attributes": {"type": "Lead"}}])),
        (Operation.INSERT, _request(rows=(1,), records=["not an object"])),  # type: ignore[list-item]
        (Operation.INSERT, _request(rows=(1,), records=[_record(Operation.UPDATE, 1)])),
        (Operation.UPDATE, _request(rows=(1,), records=[_record(Operation.INSERT, 1)])),
        (Operation.UPDATE, _request(rows=(1,), records=[_record(Operation.UPDATE, 1, Id="x")])),
        (Operation.UPSERT, _request(rows=(1,), records=[_record(Operation.INSERT, 1)])),
        (
            Operation.UPSERT,
            _request(rows=(1,), records=[_record(Operation.UPSERT, 1, Ext_Id__c="")]),
        ),
    ],
)
def test_body_that_does_not_fit_the_target_is_never_sent(
    operation: Operation, request_: CollectionsRequest
) -> None:
    client, http = _client()
    with pytest.raises(CollectionsInputError):
        client.send(_target(operation), request_)
    assert http.calls == []


def test_object_name_case_does_not_matter() -> None:
    records = [_record(Operation.INSERT, 1) | {"attributes": {"type": "contact"}}]
    answer = json.dumps([{"id": ID.format(1), "success": True, "errors": []}]).encode()
    client, _ = _client(HttpReply(200, answer))
    outcome = client.send(_target(), _request(rows=(1,), records=records))
    assert outcome.outcomes[0].status is RecordStatus.COMMITTED


# Answers: partial failure, all or none, upsert, update


def test_partial_failure_maps_each_answer_to_its_row() -> None:
    client, _ = _client(HttpReply(200, _fixture("insert-partial.json")))
    batch = client.send(_target(), _request(rows=(11, 12, 13)))
    first, second, third = batch.outcomes
    assert (first.row, first.status, first.record_id) == (11, RecordStatus.COMMITTED, ID.format(1))
    assert (second.row, second.status, second.record_id) == (12, RecordStatus.FAILED, None)
    assert second.errors[0].status_code == "REQUIRED_FIELD_MISSING"
    assert second.errors[0].fields == ("LastName",)
    assert second.errors[0].message == "Required fields are missing: [LastName]"
    assert (third.row, third.status) == (13, RecordStatus.COMMITTED)


def test_all_or_none_failure_marks_the_others_rolled_back() -> None:
    client, _ = _client(HttpReply(200, _fixture("insert-rolled-back.json")))
    batch = client.send(_target(all_or_none=True), _request(all_or_none=True))
    assert [o.status for o in batch.outcomes] == [
        RecordStatus.ROLLED_BACK,
        RecordStatus.FAILED,
        RecordStatus.ROLLED_BACK,
    ]
    assert batch.outcomes[1].errors[0].status_code == "INVALID_EMAIL_ADDRESS"


def test_all_or_none_failure_answered_as_400_is_read_per_record() -> None:
    client, _ = _client(HttpReply(400, _fixture("insert-rolled-back.json")))
    batch = client.send(_target(all_or_none=True), _request(all_or_none=True))
    assert batch.count(RecordStatus.ROLLED_BACK) == 2
    assert batch.count(RecordStatus.FAILED) == 1


def test_upsert_keeps_the_created_flag() -> None:
    client, _ = _client(HttpReply(200, _fixture("upsert-mixed.json")))
    batch = client.send(_target(Operation.UPSERT), _request(Operation.UPSERT))
    assert [(o.status, o.created) for o in batch.outcomes] == [
        (RecordStatus.COMMITTED, True),
        (RecordStatus.COMMITTED, False),
        (RecordStatus.FAILED, False),
    ]


def test_update_answer_must_name_the_ids_sent() -> None:
    client, _ = _client(HttpReply(200, _fixture("update-ok.json")))
    batch = client.send(_target(Operation.UPDATE), _request(Operation.UPDATE, (1, 2)))
    assert batch.count(RecordStatus.COMMITTED) == 2


def test_update_sent_with_15_character_ids_matches_18_character_answers() -> None:
    records = [_record(Operation.UPDATE, n, Id=ID.format(n)[:15]) for n in (1, 2)]
    client, _ = _client(HttpReply(200, _fixture("update-ok.json")))
    batch = client.send(
        _target(Operation.UPDATE), _request(Operation.UPDATE, (1, 2), records=records)
    )
    assert batch.count(RecordStatus.COMMITTED) == 2


def test_update_answer_for_another_id_is_unknown() -> None:
    answer = json.dumps(
        [
            {"id": ID.format(1), "success": True, "errors": []},
            {"id": ID.format(9), "success": True, "errors": []},
        ]
    ).encode()
    client, _ = _client(HttpReply(200, answer))
    with pytest.raises(CollectionsOutcomeUnknownError):
        client.send(_target(Operation.UPDATE), _request(Operation.UPDATE, (1, 2)))


# Errors: refusals, access, and every way the outcome can be in doubt


def test_refusal_of_the_whole_request_carries_only_status_and_code() -> None:
    client, _ = _client(HttpReply(400, _fixture("refused.json")))
    with pytest.raises(CollectionsRefusedError) as caught:
        client.send(_target(), _request())
    assert (caught.value.status, caught.value.error_code) == (400, "INVALID_FIELD")
    assert "Synthetic__c" not in caught.value.message


@pytest.mark.parametrize("body", [b"", b"<html>", b'[{"errorCode":"lower"}]', b"{}"])
def test_refusal_without_a_readable_code(body: bytes) -> None:
    client, _ = _client(HttpReply(404, body))
    with pytest.raises(CollectionsRefusedError) as caught:
        client.send(_target(), _request())
    assert caught.value.error_code is None


@pytest.mark.parametrize("status", [401, 403])
def test_access_denied(status: int) -> None:
    client, _ = _client(HttpReply(status, b'[{"errorCode":"INVALID_SESSION_ID"}]'))
    with pytest.raises(CollectionsAccessDeniedError) as caught:
        client.send(_target(), _request())
    assert caught.value.status == status


@pytest.mark.parametrize(
    "reply",
    [
        TimeoutError("timed out"),
        ConnectionResetError("reset"),
        HttpReply(500, b'[{"errorCode":"UNKNOWN_EXCEPTION"}]'),
        HttpReply(503, b""),
        HttpReply(302, b""),
        HttpReply(200, b"not json"),
        HttpReply(200, b"{}"),
        HttpReply(200, json.dumps([{"id": ID.format(1), "success": True}]).encode()),
        HttpReply(200, json.dumps([{"success": "yes"}] * 3).encode()),
        HttpReply(200, json.dumps([{"success": True, "errors": []}] * 3).encode()),
        HttpReply(200, json.dumps([{"id": "bad", "success": True, "errors": []}] * 3).encode()),
        HttpReply(200, json.dumps([{"success": False, "errors": []}] * 3).encode()),
        HttpReply(
            200,
            json.dumps(
                [{"success": False, "errors": [{"statusCode": "bad code", "message": ""}]}] * 3
            ).encode(),
        ),
        HttpReply(200, json.dumps([{"success": False, "errors": ["text"]}] * 3).encode()),
        HttpReply(
            200,
            json.dumps(
                [{"id": ID.format(1), "success": True, "errors": [], "created": "yes"}] * 3
            ).encode(),
        ),
        HttpReply(
            200,
            json.dumps(
                [{"id": ID.format(1), "success": True, "errors": [{"statusCode": "X"}]}] * 3
            ).encode(),
        ),
    ],
    ids=lambda reply: (
        type(reply).__name__ if isinstance(reply, BaseException) else str(reply.status)
    ),
)
def test_outcome_in_doubt_is_unknown(reply: HttpReply | BaseException) -> None:
    client, http = _client(reply)
    with pytest.raises(CollectionsOutcomeUnknownError) as caught:
        client.send(_target(), _request())
    assert "nothing is sent again" in caught.value.message
    assert len(http.calls) == 1


def test_a_failed_send_is_never_retried() -> None:
    client, http = _client(TimeoutError("timed out"), HttpReply(200, b"[]"))
    with pytest.raises(CollectionsOutcomeUnknownError):
        client.send(_target(), _request())
    assert len(http.calls) == 1


def test_answer_larger_than_the_limit_is_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("dataloaderpp.connectors.salesforce.collections.MAX_ANSWER_BYTES", 10)
    client, _ = _client(HttpReply(200, _fixture("insert-partial.json")))
    with pytest.raises(CollectionsOutcomeUnknownError):
        client.send(_target(), _request())


def test_messages_are_cleaned_and_cut() -> None:
    answer = json.dumps(
        [
            {
                "success": False,
                "errors": [
                    {"statusCode": "X", "message": "line\nbreak" + "y" * 3000, "fields": ["F\n"]}
                ],
            }
        ]
    ).encode()
    request = _request(rows=(1,))
    batch = parse_answer(answer, request, (None,))
    error = batch.outcomes[0].errors[0]
    assert error.message.startswith("line break")
    assert len(error.message) == 2000
    assert error.fields == ("F ",)


def test_answer_the_contract_refuses_is_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("dataloaderpp.connectors.salesforce.collections.MAX_ERRORS", 100)
    errors = [{"statusCode": "X", "message": "", "fields": []}] * 60
    answer = json.dumps([{"success": False, "errors": errors}]).encode()
    with pytest.raises(CollectionsOutcomeUnknownError):
        parse_answer(answer, _request(rows=(1,)), (None,))


@pytest.mark.parametrize(
    "error",
    [SalesforceAuthError(), SfCliSignInExpiredError()],
    ids=["refused", "cli-expired"],
)
def test_a_refused_token_refresh_is_access_denied_not_a_crash(error: Exception) -> None:
    """Review, Dec 22: the transport raises SalesforceAuthError when the refresh after a
    401 fails. The write was answered 401, so nothing was applied: access denied."""
    client, _ = _client(error)
    with pytest.raises(CollectionsAccessDeniedError) as caught:
        client.send(_target(), _request())
    assert caught.value.status == 401


@pytest.mark.parametrize(
    "error",
    [SalesforceReplyError("too large"), SalesforceUnreachableError("bad proxy")],
    ids=["reply", "unreachable"],
)
def test_a_transport_error_after_a_write_is_unknown(error: Exception) -> None:
    """Review, Dec 22: an answer the transport could not read leaves the outcome unknown,
    so the run keeps the outcomes it already has."""
    client, http = _client(error)
    with pytest.raises(CollectionsOutcomeUnknownError):
        client.send(_target(), _request())
    assert len(http.calls) == 1
