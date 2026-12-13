"""INT-028: SOQL lookups over a fake GET transport; nothing reaches a real org."""

import json
from urllib.parse import parse_qs, urlsplit

import pytest

from dataloaderpp.connectors.salesforce.lookups import SoqlRecordFinder
from dataloaderpp.connectors.salesforce.schema.client import HttpReply
from dataloaderpp.core.lookups import (
    MAX_BATCH_VALUES,
    LookupAccessDeniedError,
    LookupNameInvalidError,
    LookupQueryError,
    LookupResponseInvalidError,
)
from dataloaderpp.core.schema import UnsupportedApiVersionError

ACC1 = "001Dn0000000Ac1AAA"
ACC2 = "001Dn0000000Ac2AAA"


class FakeHttp:
    def __init__(self, *replies: HttpReply) -> None:
        self.replies = list(replies)
        self.paths: list[str] = []

    def get(self, path: str) -> HttpReply:
        self.paths.append(path)
        return self.replies.pop(0)


def _page(records: list[dict[str, object]], next_url: str | None = None) -> HttpReply:
    body: dict[str, object] = {
        "totalSize": len(records),
        "done": next_url is None,
        "records": records,
    }
    if next_url:
        body["nextRecordsUrl"] = next_url
    return HttpReply(200, json.dumps(body).encode())


def _soql(path: str) -> str:
    parts = urlsplit(path)
    assert parts.path == "/services/data/v62.0/query/"
    return parse_qs(parts.query, strict_parsing=True)["q"][0]


def test_key_query_and_answer() -> None:
    http = FakeHttp(
        _page([{"attributes": {"type": "Account"}, "Id": ACC1, "Legacy_Key__c": "K-1"}])
    )
    found = SoqlRecordFinder(http, "62.0").find("Account", "Legacy_Key__c", ["K-1", "K-2"])
    assert found == [("K-1", ACC1)]
    assert _soql(http.paths[0]) == (
        "SELECT Id, Legacy_Key__c FROM Account WHERE Legacy_Key__c IN ('K-1', 'K-2')"
    )


def test_id_query_returns_the_id_as_key() -> None:
    http = FakeHttp(_page([{"Id": ACC1}]))
    found = SoqlRecordFinder(http, "62.0").find("Account", "Id", [ACC1[:15]])
    assert found == [(ACC1, ACC1)]
    assert _soql(http.paths[0]) == f"SELECT Id FROM Account WHERE Id IN ('{ACC1[:15]}')"  # noqa: S608 - the expected query text


@pytest.mark.parametrize(
    ("value", "quoted"),
    [
        ("O'Brien", r"'O\'Brien'"),
        ("back\\slash", r"'back\\slash'"),
        ("x' OR Name != '", r"'x\' OR Name != \''"),
        ('say "hi"', r"'say \"hi\"'"),
        ("line\nbreak\ttab\rret", r"'line\nbreak\ttab\rret'"),
        ("100%_done", "'100%_done'"),
    ],
)
def test_values_are_escaped_inside_quotes(value: str, quoted: str) -> None:
    http = FakeHttp(_page([]))
    SoqlRecordFinder(http, "62.0").find("Account", "Legacy_Key__c", [value])
    assert (
        _soql(http.paths[0])
        == f"SELECT Id, Legacy_Key__c FROM Account WHERE Legacy_Key__c IN ({quoted})"  # noqa: S608
    )


def test_pages_are_followed_on_the_same_query_path() -> None:
    http = FakeHttp(
        _page(
            [{"Id": ACC1, "Legacy_Key__c": "K-1"}], "/services/data/v62.0/query/01gDn00000Abc-2000"
        ),
        _page([{"Id": ACC2, "Legacy_Key__c": "K-2"}]),
    )
    found = SoqlRecordFinder(http, "62.0").find("Account", "Legacy_Key__c", ["K-1", "K-2"])
    assert found == [("K-1", ACC1), ("K-2", ACC2)]
    assert http.paths[1] == "/services/data/v62.0/query/01gDn00000Abc-2000"


@pytest.mark.parametrize(
    "next_url",
    [
        "https://evil.example.invalid/services/data/v62.0/query/01g-2000",
        "/services/data/v62.0/sobjects/Account/",
        "/services/data/v62.0/query/../sobjects",
        "//evil.example.invalid/x",
    ],
)
def test_pages_elsewhere_are_refused(next_url: str) -> None:
    http = FakeHttp(_page([{"Id": ACC1, "Legacy_Key__c": "K-1"}], next_url))
    with pytest.raises(LookupResponseInvalidError):
        SoqlRecordFinder(http, "62.0").find("Account", "Legacy_Key__c", ["K-1"])
    assert len(http.paths) == 1


@pytest.mark.parametrize(
    ("object_name", "key_field"),
    [
        ("Bad Name", "Id"),
        ("Account", "Name, (SELECT Id FROM Contacts)"),
        ("Account", ""),
        ("1Account", "Id"),
    ],
)
def test_bad_names_are_refused_before_any_request(object_name: str, key_field: str) -> None:
    http = FakeHttp()
    with pytest.raises(LookupNameInvalidError):
        SoqlRecordFinder(http, "62.0").find(object_name, key_field, ["x"])
    assert http.paths == []


def test_no_values_no_request() -> None:
    http = FakeHttp()
    assert SoqlRecordFinder(http, "62.0").find("Account", "Id", []) == []
    assert http.paths == []


def test_too_many_values_for_one_query() -> None:
    http = FakeHttp()
    with pytest.raises(LookupQueryError):
        SoqlRecordFinder(http, "62.0").find("Account", "Id", ["x"] * (MAX_BATCH_VALUES + 1))
    assert http.paths == []


def test_old_api_version_is_refused() -> None:
    with pytest.raises(UnsupportedApiVersionError):
        SoqlRecordFinder(FakeHttp(), "50.0")


SECRET_BODY = b'[{"message":"Canary body K-SECRET-77","errorCode":"X"}]'


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        (HttpReply(401, SECRET_BODY), LookupAccessDeniedError),
        (HttpReply(403, SECRET_BODY), LookupAccessDeniedError),
        (
            HttpReply(400, b'[{"message":"K-SECRET-77","errorCode":"INVALID_TYPE"}]'),
            LookupAccessDeniedError,
        ),
        (
            HttpReply(400, b'[{"message":"K-SECRET-77","errorCode":"INVALID_FIELD"}]'),
            LookupAccessDeniedError,
        ),
        (HttpReply(400, SECRET_BODY), LookupQueryError),
        (HttpReply(400, b"not json K-SECRET-77"), LookupQueryError),
        (
            HttpReply(400, b'{"errorCode": "INVALID_TYPE", "message": "K-SECRET-77"}'),
            LookupQueryError,
        ),
        (HttpReply(500, SECRET_BODY), LookupQueryError),
    ],
)
def test_failures_are_typed_and_never_quote_the_body_or_values(
    reply: HttpReply, error: type[Exception]
) -> None:
    with pytest.raises(error) as caught:
        SoqlRecordFinder(FakeHttp(reply), "62.0").find("Account", "Legacy_Key__c", ["K-SECRET-77"])
    assert "K-SECRET-77" not in str(caught.value)
    assert "Canary" not in str(caught.value)


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        b"[]",
        b'{"done": true}',
        b'{"done": true, "records": [{"Legacy_Key__c": "K-1"}]}',
        b'{"done": true, "records": [{"Id": "short", "Legacy_Key__c": "K-1"}]}',
        b'{"done": true, "records": [{"Id": "001Dn0000000Ac1AAA", "Legacy_Key__c": 5}]}',
        b'{"done": true, "records": [{"Id": "001Dn0000000Ac1AAA"}]}',
        b'{"done": false, "records": []}',
    ],
)
def test_bad_answers_are_refused(body: bytes) -> None:
    with pytest.raises(LookupResponseInvalidError) as caught:
        SoqlRecordFinder(FakeHttp(HttpReply(200, body)), "62.0").find(
            "Account", "Legacy_Key__c", ["K-1"]
        )
    assert "K-1" not in str(caught.value)
