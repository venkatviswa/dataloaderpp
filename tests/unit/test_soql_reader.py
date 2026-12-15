"""INT-025: RestSoqlReader over a fake GET transport; nothing reaches a real org."""

import json
from urllib.parse import parse_qs, urlsplit

import pytest

from dataloaderpp.connectors.salesforce.schema.client import HttpReply
from dataloaderpp.connectors.salesforce.soql import RestSoqlReader
from dataloaderpp.core.bulk_query import QueryOperation
from dataloaderpp.core.schema import UnsupportedApiVersionError
from dataloaderpp.core.soql import (
    SoqlAccessDeniedError,
    SoqlRefusedError,
    SoqlResponseInvalidError,
)

QUERY = "/services/data/v62.0/query/"
QUERY_ALL = "/services/data/v62.0/queryAll/"
SOQL = "SELECT Id, Name, Owner.Name FROM Account WHERE Name = 'Ashby Freight'"


class FakeHttp:
    def __init__(self, *replies: HttpReply) -> None:
        self.replies = list(replies)
        self.paths: list[str] = []

    def get(self, path: str) -> HttpReply:
        self.paths.append(path)
        return self.replies.pop(0)


def _reply(body: object, status: int = 200) -> HttpReply:
    return HttpReply(status, json.dumps(body).encode())


def _page(records: list[dict[str, object]], total: int, next_url: str | None = None) -> HttpReply:
    body: dict[str, object] = {"totalSize": total, "done": next_url is None, "records": records}
    if next_url:
        body["nextRecordsUrl"] = next_url
    return _reply(body)


def _account(n: int, owner: str | None = "Dana Reyes") -> dict[str, object]:
    return {
        "attributes": {"type": "Account", "url": f"/x/{n}"},
        "Id": f"001SYNTH00000{n:03d}AAA",
        "Name": f"Account {n}",
        "Owner": None if owner is None else {"attributes": {"type": "User"}, "Name": owner},
    }


def _q(path: str, base: str = QUERY) -> str:
    parts = urlsplit(path)
    assert parts.path == base
    return parse_qs(parts.query, strict_parsing=True)["q"][0]


def test_count_uses_the_count_query_on_the_chosen_endpoint() -> None:
    http = FakeHttp(_reply({"totalSize": 1940, "done": True, "records": []}))
    reader = RestSoqlReader(http, "62.0")
    assert reader.count("SELECT COUNT() FROM Account", QueryOperation.QUERY_ALL) == 1940
    assert _q(http.paths[0], QUERY_ALL) == "SELECT COUNT() FROM Account"


def test_pages_flatten_records_and_follow_next_pages() -> None:
    next_url = f"{QUERY}01gD0000002HU6KIAW-2000"
    http = FakeHttp(
        _page([_account(1), _account(2, owner=None)], 3, next_url),
        _page([_account(3)], 3),
    )
    pages = list(RestSoqlReader(http, "62.0").pages(SOQL, QueryOperation.QUERY))
    assert _q(http.paths[0]) == SOQL
    assert http.paths[1] == next_url
    assert [page.total_size for page in pages] == [3, 3]
    assert pages[0].columns == ("Id", "Name", "Owner.Name")
    assert pages[0].rows[0] == ("001SYNTH00000001AAA", "Account 1", "Dana Reyes")
    assert pages[0].rows[1] == ("001SYNTH00000002AAA", "Account 2", None)
    assert pages[1].rows == (("001SYNTH00000003AAA", "Account 3", "Dana Reyes"),)


def test_values_become_text_and_subqueries_become_counts() -> None:
    record = {
        "attributes": {"type": "Account"},
        "Id": "001SYNTH00000001AAA",
        "AnnualRevenue": 2400000.0,
        "NumberOfEmployees": 12,
        "IsPartner": True,
        "Contacts": {"totalSize": 2, "done": True, "records": [{}, {}]},
        "Empty": {"totalSize": 0, "done": True, "records": []},
    }
    page = next(
        RestSoqlReader(FakeHttp(_page([record], 1)), "62.0").pages("q", QueryOperation.QUERY)
    )
    assert page.columns == (
        "Id",
        "AnnualRevenue",
        "NumberOfEmployees",
        "IsPartner",
        "Contacts",
        "Empty",
    )
    assert page.rows[0] == (
        "001SYNTH00000001AAA",
        "2400000.0",
        "12",
        "true",
        "2 related records",
        "0 related records",
    )


def test_a_later_record_with_a_new_column_keeps_the_order() -> None:
    first = {"attributes": {}, "Id": "001SYNTH00000001AAA", "Owner": None}
    second = {
        "attributes": {},
        "Id": "001SYNTH00000002AAA",
        "Owner": {"attributes": {}, "Name": "Ann"},
    }
    page = next(
        RestSoqlReader(FakeHttp(_page([first, second], 2)), "62.0").pages("q", QueryOperation.QUERY)
    )
    assert page.columns == ("Id", "Owner", "Owner.Name")
    assert page.rows == (("001SYNTH00000001AAA", None, None), ("001SYNTH00000002AAA", None, "Ann"))


def test_a_next_page_elsewhere_is_refused() -> None:
    http = FakeHttp(_page([_account(1)], 2, "/services/data/v62.0/sobjects/Account/"))
    with pytest.raises(SoqlResponseInvalidError):
        list(RestSoqlReader(http, "62.0").pages(SOQL, QueryOperation.QUERY))


def test_query_all_next_pages_stay_on_query_all() -> None:
    next_url = f"{QUERY_ALL}01gD0000002HU6KIAW-2000"
    http = FakeHttp(_page([_account(1)], 2, next_url), _page([_account(2)], 2))
    pages = list(RestSoqlReader(http, "62.0").pages(SOQL, QueryOperation.QUERY_ALL))
    assert len(pages) == 2
    assert http.paths[1] == next_url


def test_malformed_query_is_refused_with_its_code_not_its_text() -> None:
    body = [{"errorCode": "MALFORMED_QUERY", "message": "unexpected token: 'Ashby Freight'"}]
    with pytest.raises(SoqlRefusedError) as caught:
        list(RestSoqlReader(FakeHttp(_reply(body, 400)), "62.0").pages(SOQL, QueryOperation.QUERY))
    assert caught.value.error_code == "MALFORMED_QUERY"
    assert "Ashby" not in str(caught.value)
    assert "MALFORMED_QUERY" in str(caught.value)


@pytest.mark.parametrize(
    "reply",
    [
        HttpReply(401, b"[]"),
        HttpReply(403, b"[]"),
        HttpReply(400, b'[{"errorCode": "INVALID_FIELD", "message": "No such column"}]'),
        HttpReply(400, b'[{"errorCode": "INVALID_TYPE", "message": "sObject type"}]'),
    ],
)
def test_access_refusals_are_typed(reply: HttpReply) -> None:
    with pytest.raises(SoqlAccessDeniedError):
        RestSoqlReader(FakeHttp(reply), "62.0").count(
            "SELECT COUNT() FROM X__c", QueryOperation.QUERY
        )


@pytest.mark.parametrize(
    "body",
    [b"not json", b"[]", b'{"done": true}', b'{"totalSize": -1, "done": true, "records": []}'],
)
def test_odd_answers_are_refused(body: bytes) -> None:
    with pytest.raises(SoqlResponseInvalidError):
        list(
            RestSoqlReader(FakeHttp(HttpReply(200, body)), "62.0").pages("q", QueryOperation.QUERY)
        )


def test_an_old_api_version_is_refused() -> None:
    with pytest.raises(UnsupportedApiVersionError):
        RestSoqlReader(FakeHttp(), "59.0")
