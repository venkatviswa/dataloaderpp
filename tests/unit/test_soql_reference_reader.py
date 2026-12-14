"""INT-030: reference reads over a fake GET transport; nothing reaches a real org (XREF-02)."""

import json
from urllib.parse import parse_qs, urlsplit

import pytest

from dataloaderpp.connectors.salesforce.schema.client import HttpReply
from dataloaderpp.connectors.salesforce.xref import SoqlReferenceReader
from dataloaderpp.core.lookups import MAX_BATCH_VALUES
from dataloaderpp.core.schema import UnsupportedApiVersionError
from dataloaderpp.core.xref import (
    Condition,
    ReferenceQuery,
    XrefAccessDeniedError,
    XrefNameInvalidError,
    XrefQueryError,
    XrefResponseInvalidError,
)

U1 = "005Dn0000000Us1AAA"
U2 = "005Dn0000000Us2AAA"
Q1 = "00GDn0000000Qu1AAA"
PATH = "/services/data/v62.0/query/"


class FakeHttp:
    def __init__(self, *replies: HttpReply) -> None:
        self.replies = list(replies)
        self.paths: list[str] = []

    def get(self, path: str) -> HttpReply:
        self.paths.append(path)
        return self.replies.pop(0)


def _page(records: list[dict[str, object]], next_url: str | None = None) -> HttpReply:
    body: dict[str, object] = {"totalSize": len(records), "done": next_url is None}
    body["records"] = [{"attributes": {"type": "X"}, **record} for record in records]
    if next_url:
        body["nextRecordsUrl"] = next_url
    return HttpReply(200, json.dumps(body).encode())


def _soql(path: str) -> str:
    parts = urlsplit(path)
    assert parts.path == PATH
    return parse_qs(parts.query, strict_parsing=True)["q"][0]


def _query(**changes: object) -> ReferenceQuery:
    data: dict[str, object] = {
        "object_name": "User",
        "fields": ("Id", "Username", "IsActive"),
        "key_field": "Username",
        "values": ("jane@acme.example.uat", "bob@acme.example.uat"),
    }
    data.update(changes)
    return ReferenceQuery.model_validate(data)


def test_user_query_and_answer() -> None:
    http = FakeHttp(_page([{"Id": U1, "Username": "jane@acme.example.uat", "IsActive": True}]))
    found = SoqlReferenceReader(http, "62.0").read(_query())
    assert found == [{"Id": U1, "Username": "jane@acme.example.uat", "IsActive": True}]
    assert _soql(http.paths[0]) == (
        "SELECT Id, Username, IsActive FROM User WHERE Username IN "
        "('jane@acme.example.uat', 'bob@acme.example.uat')"
    )


def test_fixed_conditions_are_added_from_a_closed_list() -> None:
    http = FakeHttp(_page([]), _page([]))
    reader = SoqlReferenceReader(http, "62.0")
    reader.read(
        _query(
            object_name="Group", fields=("Id", "DeveloperName"), key_field="DeveloperName"
        ).model_copy(update={"values": ("Support_Tier1",), "condition": Condition.QUEUE})
    )
    reader.read(
        ReferenceQuery(
            object_name="Pricebook2",
            fields=("Id", "Name", "IsStandard"),
            condition=Condition.STANDARD,
        )
    )
    assert _soql(http.paths[0]) == (
        "SELECT Id, DeveloperName FROM Group WHERE DeveloperName IN ('Support_Tier1') "
        "AND Type = 'Queue'"
    )
    assert _soql(http.paths[1]) == (
        "SELECT Id, Name, IsStandard FROM Pricebook2 WHERE IsStandard = true"
    )


def test_values_are_escaped() -> None:
    http = FakeHttp(_page([]))
    SoqlReferenceReader(http, "62.0").read(_query(values=("o'brien\\x@acme.example",)))
    assert "IN ('o\\'brien\\\\x@acme.example')" in _soql(http.paths[0])


def test_pages_are_followed_on_the_same_query_path_only() -> None:
    http = FakeHttp(
        _page([{"Id": U1, "Username": "a", "IsActive": True}], f"{PATH}01gDn-2000"),
        _page([{"Id": U2, "Username": "b", "IsActive": False}]),
    )
    found = SoqlReferenceReader(http, "62.0").read(_query())
    assert [record["Id"] for record in found] == [U1, U2]
    assert http.paths[1] == f"{PATH}01gDn-2000"
    elsewhere = FakeHttp(_page([], "https://evil.example/next"))
    with pytest.raises(XrefResponseInvalidError):
        SoqlReferenceReader(elsewhere, "62.0").read(_query())


@pytest.mark.parametrize(
    "query",
    [
        {"object_name": "User; DELETE"},
        {"fields": ("Id", "Username) FROM User--")},
        {"key_field": "1Bad"},
    ],
)
def test_names_are_checked(query: dict[str, object]) -> None:
    with pytest.raises(XrefNameInvalidError):
        SoqlReferenceReader(FakeHttp(), "62.0").read(_query(**query))


def test_a_query_must_be_bounded() -> None:
    reader = SoqlReferenceReader(FakeHttp(), "62.0")
    with pytest.raises(XrefQueryError):
        reader.read(_query(key_field=None, values=()))
    with pytest.raises(XrefQueryError):
        reader.read(_query(values=tuple(f"u{n}" for n in range(MAX_BATCH_VALUES + 1))))
    assert reader.read(_query(values=())) == []


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        (HttpReply(401, b""), XrefAccessDeniedError),
        (HttpReply(403, b""), XrefAccessDeniedError),
        (
            HttpReply(400, json.dumps([{"errorCode": "INVALID_FIELD"}]).encode()),
            XrefAccessDeniedError,
        ),
        (HttpReply(400, json.dumps([{"errorCode": "MALFORMED_QUERY"}]).encode()), XrefQueryError),
        (HttpReply(500, b"jane@acme.example.uat"), XrefQueryError),
        (HttpReply(200, b"not json"), XrefResponseInvalidError),
        (
            HttpReply(200, json.dumps({"done": True, "records": "x"}).encode()),
            XrefResponseInvalidError,
        ),
    ],
)
def test_refusals_map_to_typed_errors_without_values(reply: HttpReply, error: type) -> None:
    with pytest.raises(error) as caught:
        SoqlReferenceReader(FakeHttp(reply), "62.0").read(_query())
    assert "jane" not in str(caught.value)


@pytest.mark.parametrize(
    "record",
    [
        {"Id": "short", "Username": "a", "IsActive": True},
        {"Id": U1, "Username": ["a"], "IsActive": True},
        {"Id": U1, "Username": "a", "IsActive": 5},
    ],
)
def test_bad_records_are_refused(record: dict[str, object]) -> None:
    with pytest.raises(XrefResponseInvalidError):
        SoqlReferenceReader(FakeHttp(_page([record])), "62.0").read(_query())


def test_old_api_versions_are_refused() -> None:
    with pytest.raises(UnsupportedApiVersionError):
        SoqlReferenceReader(FakeHttp(), "59.0")


def test_relationship_values_keep_only_asked_fields() -> None:
    http = FakeHttp(_page([{"Id": Q1, "DeveloperName": "Support_Tier1", "Other": "x"}]))
    query = ReferenceQuery(
        object_name="Group",
        fields=("Id", "DeveloperName"),
        key_field="Id",
        values=(Q1,),
        condition=Condition.QUEUE,
    )
    assert SoqlReferenceReader(http, "62.0").read(query) == [
        {"Id": Q1, "DeveloperName": "Support_Tier1"}
    ]
