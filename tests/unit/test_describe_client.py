"""INT-024: the describe client builds safe paths and maps HTTP failures (GET only)."""

from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import pytest

from dataloaderpp.connectors.salesforce.schema import DescribeClient, HttpReply
from dataloaderpp.core.schema import (
    SchemaAccessDeniedError,
    SchemaFetchError,
    SchemaNameInvalidError,
    SchemaObjectNotFoundError,
    UnsupportedApiVersionError,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "schema"
PARTNER = "012Dn0000000SynAAA"


class RecordingHttp:
    def __init__(self, replies: dict[str, HttpReply] | None = None) -> None:
        self.replies = replies or {}
        self.paths: list[str] = []

    def get(self, path: str) -> HttpReply:
        self.paths.append(path)
        return self.replies.get(path, HttpReply(404, b'[{"errorCode":"NOT_FOUND"}]'))


def _fixture(name: str) -> HttpReply:
    return HttpReply(200, (FIXTURES / name).read_bytes())


def test_global_describe_path() -> None:
    http = RecordingHttp({"/services/data/v62.0/sobjects/": _fixture("global.json")})
    result = DescribeClient(http, "62.0").global_describe()
    assert len(result.objects) == 4
    assert http.paths == ["/services/data/v62.0/sobjects/"]


def test_object_describe_path() -> None:
    http = RecordingHttp(
        {"/services/data/v61.0/sobjects/Account/describe/": _fixture("account.json")}
    )
    assert DescribeClient(http, "61.0").object_describe("Account").name == "Account"


def test_picklists_path() -> None:
    path = f"/services/data/v62.0/ui-api/object-info/Account/picklist-values/{PARTNER}"
    http = RecordingHttp({path: _fixture("picklists-partner.json")})
    result = DescribeClient(http, "62.0").record_type_picklists("Account", PARTNER)
    assert set(result.fields) == {"Type", "Sub_Type__c"}


def test_client_refuses_versions_below_minimum() -> None:
    with pytest.raises(UnsupportedApiVersionError):
        DescribeClient(RecordingHttp(), "59.0")


@pytest.mark.parametrize(
    "name",
    [
        "../Account",
        "Account/describe",
        "Acc ount",
        "Account?x=1",
        "",
        "1Account",
        "Ä" + "x",
        "a" * 81,
    ],
)
def test_names_are_checked_before_any_request(name: str) -> None:
    http = RecordingHttp()
    client = DescribeClient(http, "62.0")
    with pytest.raises(SchemaNameInvalidError) as caught:
        client.object_describe(name)
    assert http.paths == []
    if name:
        assert name not in str(caught.value)


@pytest.mark.parametrize("record_type_id", ["001" + "A" * 15, "012../../x", "", "012" + "A" * 20])
def test_record_type_ids_are_checked(record_type_id: str) -> None:
    http = RecordingHttp()
    with pytest.raises(SchemaNameInvalidError):
        DescribeClient(http, "62.0").record_type_picklists("Account", record_type_id)
    assert http.paths == []


SECRET = b"ACME-CANARY-ACCOUNT-7731"


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (404, SchemaObjectNotFoundError),
        (401, SchemaAccessDeniedError),
        (403, SchemaAccessDeniedError),
        (500, SchemaFetchError),
        (503, SchemaFetchError),
        (302, SchemaFetchError),
        (400, SchemaFetchError),
    ],
)
def test_http_failures_are_typed_and_quote_nothing(status: int, error: type[Exception]) -> None:
    http = RecordingHttp(
        {"/services/data/v62.0/sobjects/Account/describe/": HttpReply(status, SECRET)}
    )
    with pytest.raises(error) as caught:
        DescribeClient(http, "62.0").object_describe("Account")
    assert SECRET.decode() not in str(caught.value)
    assert str(status) in str(caught.value) or status in (404, 401, 403)


def test_client_only_gets() -> None:
    assert not hasattr(DescribeClient, "post")
    http = RecordingHttp({"/services/data/v62.0/sobjects/": _fixture("global.json")})
    DescribeClient(http, "62.0").global_describe()
    assert all(path.startswith("/services/data/v62.0/") for path in http.paths)


# INT-032: conditional describe.


class SendingHttp(RecordingHttp):
    def __init__(self, reply: HttpReply) -> None:
        super().__init__()
        self.reply = reply
        self.sent: list[tuple[str, str, tuple[tuple[str, str], ...]]] = []

    def send(
        self, method: str, path: str, body: bytes, *, headers: Sequence[tuple[str, str]]
    ) -> HttpReply:
        assert body == b""
        self.sent.append((method, path, tuple(headers)))
        return self.reply


SINCE = datetime(2026, 12, 3, 8, 5, 9, tzinfo=UTC)


def test_conditional_describe_sends_if_modified_since() -> None:
    http = SendingHttp(HttpReply(304, b""))
    assert DescribeClient(http, "62.0").object_describe_since("Account", SINCE) is None
    assert http.sent == [
        (
            "GET",
            "/services/data/v62.0/sobjects/Account/describe/",
            (("If-Modified-Since", "Thu, 03 Dec 2026 08:05:09 GMT"),),
        )
    ]
    assert http.paths == []


def test_conditional_describe_returns_a_changed_object() -> None:
    http = SendingHttp(_fixture("account.json"))
    found = DescribeClient(http, "62.0").object_describe_since("Account", SINCE)
    assert found is not None
    assert found.name == "Account"


def test_conditional_describe_maps_failures() -> None:
    with pytest.raises(SchemaAccessDeniedError):
        DescribeClient(SendingHttp(HttpReply(403, b"")), "62.0").object_describe_since(
            "Account", SINCE
        )


def test_conditional_describe_without_send_fetches_in_full() -> None:
    http = RecordingHttp(
        {"/services/data/v62.0/sobjects/Account/describe/": _fixture("account.json")}
    )
    found = DescribeClient(http, "62.0").object_describe_since("Account", SINCE)
    assert found is not None
    assert http.paths == ["/services/data/v62.0/sobjects/Account/describe/"]
