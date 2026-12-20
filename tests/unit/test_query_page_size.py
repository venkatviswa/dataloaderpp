"""INT-123 (moved from INT-122): Bulk query result pages past the 64 MiB reply cap. The
query client gets a transport whose reply cap fits a page, up to 1 GiB."""

import ssl
from dataclasses import dataclass, field

import pytest

from dataloaderpp.connectors.salesforce.bulk_query import BulkQueryClient
from dataloaderpp.connectors.salesforce.transport import MAX_REPLY_BYTES, SalesforceHttp
from dataloaderpp.core.bulk_query import QUERY_PAGE_BYTES
from dataloaderpp.core.signin import SalesforceReplyError
from tests.unit._signin_fakes import INSTANCE_URL, FakeConnectionFactory, FakeTokens

CONTEXT = ssl.create_default_context()
JOB_ID = "750R0000000zLfWIAU"
PAGE_BYTES = 300 * 1024 * 1024


@dataclass
class PageReply:
    status: int
    body: bytes
    headers: list[tuple[str, str]] = field(default_factory=list)
    position: int = 0

    def read(self, amount: int | None = None) -> bytes:
        end = len(self.body) if amount is None else self.position + amount
        piece = self.body[self.position : end]
        self.position += len(piece)
        return piece

    def getheaders(self) -> list[tuple[str, str]]:
        return self.headers


def _page(size: int) -> bytes:
    header = b'"Id","Name"\n'
    row = b'"001SYNTH000000A1","Synthetic Account"\n'
    return header + row * ((size - len(header)) // len(row) + 1)


def _reply(body: bytes) -> PageReply:
    return PageReply(200, body, [("Sforce-Locator", "null"), ("Sforce-NumberOfRecords", "1")])


def _http(factory: FakeConnectionFactory) -> SalesforceHttp:
    return SalesforceHttp(
        INSTANCE_URL, FakeTokens(), CONTEXT, connection_factory=factory, environ={}
    )


def test_a_300_mb_page_is_read_through_the_wide_transport() -> None:
    body = _page(PAGE_BYTES)
    assert len(body) > MAX_REPLY_BYTES
    factory = FakeConnectionFactory([_reply(body)])  # type: ignore[list-item]
    wide = _http(factory).with_reply_cap(QUERY_PAGE_BYTES)
    page = BulkQueryClient(wide, "62.0", max_page_bytes=QUERY_PAGE_BYTES).page(JOB_ID, None, None)
    assert len(page.body) == len(body)
    assert page.locator is None


def test_the_ordinary_transport_still_stops_at_64_mib() -> None:
    body = _page(MAX_REPLY_BYTES + 1024)
    factory = FakeConnectionFactory([_reply(body)])  # type: ignore[list-item]
    with pytest.raises(SalesforceReplyError):
        BulkQueryClient(_http(factory), "62.0").page(JOB_ID, None, None)


def test_the_wide_copy_shares_the_sign_in_and_keeps_its_own_cap() -> None:
    tokens = FakeTokens()
    http = SalesforceHttp(
        INSTANCE_URL, tokens, CONTEXT, connection_factory=FakeConnectionFactory([]), environ={}
    )
    wide = http.with_reply_cap(QUERY_PAGE_BYTES)
    assert wide is not http
    assert wide.max_reply_bytes == QUERY_PAGE_BYTES
    assert http.max_reply_bytes == MAX_REPLY_BYTES
    with pytest.raises(ValueError, match="reply cap"):
        http.with_reply_cap(0)
