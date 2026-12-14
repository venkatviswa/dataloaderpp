"""INT-021: reading the org and user a session reached (CON-04)."""

import json
import ssl
from collections.abc import Mapping
from urllib.parse import parse_qs, urlsplit

import pytest

from dataloaderpp.connectors.salesforce.auth.identity import read_identity, soql_quote
from dataloaderpp.connectors.salesforce.schema.client import HttpReply
from dataloaderpp.core.bindings import VerifiedType
from dataloaderpp.core.schema import UnsupportedApiVersionError
from dataloaderpp.core.signin import (
    SalesforceAuthError,
    SalesforceReplyError,
    SalesforceUnreachableError,
    SfCliFailedError,
)
from tests.unit._signin_fakes import INSTANCE_URL, ORG_15, ORG_ID, OTHER_ORG_ID, USER_ID, USERNAME


def _versions(*versions: str) -> bytes:
    return json.dumps([{"version": v, "url": f"/services/data/v{v}"} for v in versions]).encode()


def _records(*records: Mapping[str, object]) -> bytes:
    return json.dumps({"totalSize": len(records), "done": True, "records": list(records)}).encode()


ORG_ROW = {
    "attributes": {"type": "Organization"},
    "Id": ORG_ID,
    "IsSandbox": True,
    "OrganizationType": "Enterprise Edition",
    "TrialExpirationDate": None,
}
USER_ROW = {"attributes": {"type": "User"}, "Id": USER_ID}


class FakeGet:
    def __init__(self, replies: dict[str, HttpReply]) -> None:
        self.replies = replies
        self.paths: list[str] = []

    def get(self, path: str) -> HttpReply:
        self.paths.append(path)
        if path == "/services/data/":
            return self.replies["versions"]
        query = parse_qs(urlsplit(path).query)["q"][0]
        return self.replies["org" if "FROM Organization" in query else "user"]


def _http(**changes: HttpReply) -> FakeGet:
    replies = {
        "versions": HttpReply(200, _versions("59.0", "66.0", "62.0")),
        "org": HttpReply(200, _records(ORG_ROW)),
        "user": HttpReply(200, _records(USER_ROW)),
    }
    return FakeGet(replies | changes)


def _read(http: FakeGet, org_id: str = ORG_ID) -> object:
    return read_identity(http, username=USERNAME, expected_org_id=org_id, instance_url=INSTANCE_URL)


def test_identity_from_the_newest_version() -> None:
    http = _http()
    found = _read(http)
    assert found.org_id == ORG_ID  # type: ignore[attr-defined]
    assert found.user_id == USER_ID  # type: ignore[attr-defined]
    assert found.verified_type is VerifiedType.SANDBOX  # type: ignore[attr-defined]
    assert found.api_version == "66.0"  # type: ignore[attr-defined]
    assert all(
        p == "/services/data/" or p.startswith("/services/data/v66.0/query?q=") for p in http.paths
    )
    org_query = parse_qs(urlsplit(http.paths[1]).query)["q"][0]
    assert org_query == (
        "SELECT Id, IsSandbox, OrganizationType, TrialExpirationDate FROM Organization LIMIT 1"
    )


def test_fifteen_character_org_from_sf_still_matches() -> None:
    assert _read(_http(), org_id=ORG_15).org_id == ORG_ID  # type: ignore[attr-defined]


def test_username_is_quoted_for_soql() -> None:
    assert soql_quote("o'brien\\x@example.invalid") == "'o\\'brien\\\\x@example.invalid'"
    http = _http()
    _read(http)
    user_query = parse_qs(urlsplit(http.paths[2]).query)["q"][0]
    assert user_query == f"SELECT Id FROM User WHERE Username = '{USERNAME}' LIMIT 2"  # noqa: S608 - expected text


def test_old_org_is_refused() -> None:
    with pytest.raises(UnsupportedApiVersionError):
        _read(_http(versions=HttpReply(200, _versions("58.0", "59.0"))))


def test_org_must_be_the_one_sf_reported() -> None:
    with pytest.raises(SfCliFailedError, match="different org"):
        _read(_http(), org_id=OTHER_ORG_ID)


def test_user_must_be_found_once() -> None:
    with pytest.raises(SalesforceReplyError):
        _read(_http(user=HttpReply(200, _records())))
    with pytest.raises(SalesforceReplyError):
        _read(_http(user=HttpReply(200, _records(USER_ROW, USER_ROW))))


def test_refused_token_and_other_failures() -> None:
    with pytest.raises(SalesforceAuthError):
        _read(_http(versions=HttpReply(401, b"[]")))
    with pytest.raises(SalesforceReplyError) as caught:
        _read(_http(org=HttpReply(403, b'[{"message":"synthetic.user@example.invalid"}]')))
    assert USERNAME not in str(caught.value)
    with pytest.raises(SalesforceReplyError):
        _read(_http(org=HttpReply(200, b"not json")))


def test_unreachable_and_untrusted_certificates() -> None:
    class Down:
        def __init__(self, error: OSError) -> None:
            self.error = error

        def get(self, path: str) -> HttpReply:
            raise self.error

    with pytest.raises(SalesforceUnreachableError, match="couldn't be reached"):
        _read(Down(ConnectionError("synthetic")))  # type: ignore[arg-type]
    with pytest.raises(SalesforceUnreachableError, match="certificate"):
        _read(Down(ssl.SSLCertVerificationError("synthetic")))  # type: ignore[arg-type]
