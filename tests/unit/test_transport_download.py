"""INT-122: streamed downloads past the 64 MiB reply cap, with gzip and a ceiling."""

import gzip
import io
import ssl
from dataclasses import dataclass, field

import pytest

from dataloaderpp.connectors.salesforce.transport import (
    DOWNLOAD_CHUNK_BYTES,
    MAX_REPLY_BYTES,
    SalesforceHttp,
)
from dataloaderpp.core.signin import SalesforceReplyError, SalesforceReplyTooLargeError
from tests.unit._signin_fakes import (
    ACCESS_TOKEN,
    FRESH_TOKEN,
    INSTANCE_URL,
    FakeConnectionFactory,
    FakeTokens,
)

CONTEXT = ssl.create_default_context()
PATH = "/services/data/v60.0/jobs/ingest/750Dn000000TestAAA/successfulResults/"


@dataclass
class StreamReply:
    """An answer read piece by piece, as http.client gives it; it counts the reads."""

    status: int
    body: bytes
    headers: list[tuple[str, str]] = field(default_factory=list)
    position: int = 0
    reads: int = 0
    largest: int = 0

    def read(self, amount: int | None = None) -> bytes:
        self.reads += 1
        end = len(self.body) if amount is None else self.position + amount
        piece = self.body[self.position : end]
        self.position += len(piece)
        self.largest = max(self.largest, len(piece))
        return piece

    def getheaders(self) -> list[tuple[str, str]]:
        return self.headers


def _http(factory: FakeConnectionFactory, tokens: FakeTokens | None = None) -> SalesforceHttp:
    return SalesforceHttp(
        INSTANCE_URL, tokens or FakeTokens(), CONTEXT, connection_factory=factory, environ={}
    )


def _csv(size: int) -> bytes:
    line = b'"sf__Id","sf__Created","Name"\n'
    row = b'"001Dn000000TestAAA","true","Synthetic Account"\n'
    return line + row * ((size - len(line)) // len(row) + 1)


def test_an_answer_over_the_reply_cap_streams_whole() -> None:
    body = _csv(MAX_REPLY_BYTES + 16 * 1024 * 1024)
    reply = StreamReply(200, body)
    out = io.BytesIO()
    answer = _http(FakeConnectionFactory([reply])).download(  # type: ignore[list-item]
        PATH, out, accept="text/csv", max_bytes=512 * 1024 * 1024
    )
    assert answer.status == 200
    assert answer.body == b""
    assert out.getvalue() == body
    assert reply.largest <= DOWNLOAD_CHUNK_BYTES


def test_get_still_refuses_an_answer_over_the_reply_cap() -> None:
    factory = FakeConnectionFactory([StreamReply(200, b"x" * 2048)])  # type: ignore[list-item]
    http = SalesforceHttp(
        INSTANCE_URL,
        FakeTokens(),
        CONTEXT,
        connection_factory=factory,
        environ={},
        max_reply_bytes=1024,
    )
    with pytest.raises(SalesforceReplyError):
        http.get(PATH)


def test_gzip_is_asked_for_and_unpacked() -> None:
    body = _csv(3 * DOWNLOAD_CHUNK_BYTES)
    reply = StreamReply(200, gzip.compress(body), [("Content-Encoding", "gzip")])
    factory = FakeConnectionFactory([reply])  # type: ignore[list-item]
    out = io.BytesIO()
    _http(factory).download(PATH, out, accept="text/csv", max_bytes=len(body))
    assert out.getvalue() == body
    _, path, _, headers = factory.requests[0]
    assert path == PATH
    assert headers["Accept-Encoding"] == "gzip"
    assert headers["Accept"] == "text/csv"
    assert headers["Authorization"] == f"Bearer {ACCESS_TOKEN}"


def test_a_plain_answer_works_though_gzip_was_asked_for() -> None:
    out = io.BytesIO()
    factory = FakeConnectionFactory([StreamReply(200, b"a,b\n1,2\n")])  # type: ignore[list-item]
    _http(factory).download(PATH, out, accept="text/csv", max_bytes=100)
    assert out.getvalue() == b"a,b\n1,2\n"


def test_an_answer_past_the_ceiling_stops() -> None:
    out = io.BytesIO()
    reply = StreamReply(200, b"x" * (5 * DOWNLOAD_CHUNK_BYTES))
    factory = FakeConnectionFactory([reply])  # type: ignore[list-item]
    with pytest.raises(SalesforceReplyTooLargeError) as caught:
        _http(factory).download(PATH, out, accept="text/csv", max_bytes=2 * DOWNLOAD_CHUNK_BYTES)
    assert len(out.getvalue()) <= 2 * DOWNLOAD_CHUNK_BYTES
    assert reply.position < len(reply.body)
    assert ACCESS_TOKEN not in str(caught.value)
    assert factory.closed == 1


def test_a_packed_answer_that_unpacks_past_the_ceiling_stops() -> None:
    bomb = gzip.compress(b"\0" * (50 * DOWNLOAD_CHUNK_BYTES))
    out = io.BytesIO()
    reply = StreamReply(200, bomb, [("content-encoding", "gzip")])
    with pytest.raises(SalesforceReplyTooLargeError):
        _http(FakeConnectionFactory([reply])).download(  # type: ignore[list-item]
            PATH, out, accept="text/csv", max_bytes=DOWNLOAD_CHUNK_BYTES
        )
    assert len(out.getvalue()) <= DOWNLOAD_CHUNK_BYTES


def test_a_broken_or_cut_packed_answer_is_refused() -> None:
    packed = gzip.compress(b"a,b\n" * 1000)
    for body in (b"not gzip at all", packed[: len(packed) // 2]):
        reply = StreamReply(200, body, [("Content-Encoding", "gzip")])
        with pytest.raises(SalesforceReplyError) as caught:
            _http(FakeConnectionFactory([reply])).download(  # type: ignore[list-item]
                PATH, io.BytesIO(), accept="text/csv", max_bytes=1_000_000
            )
        assert not isinstance(caught.value, SalesforceReplyTooLargeError)


def test_an_error_answer_comes_back_short_and_writes_nothing() -> None:
    out = io.BytesIO()
    body = b'[{"errorCode":"NOT_FOUND","message":"x"}]' + b" " * (200 * 1024)
    factory = FakeConnectionFactory([StreamReply(404, body)])  # type: ignore[list-item]
    answer = _http(factory).download(PATH, out, accept="text/csv", max_bytes=100)
    assert answer.status == 404
    assert answer.body.startswith(b'[{"errorCode":"NOT_FOUND"')
    assert len(answer.body) <= 64 * 1024
    assert out.getvalue() == b""


def test_a_packed_error_answer_comes_back_unpacked() -> None:
    """Review, Dec 22: gzip is asked for before the status is known, so an error answer
    can come packed. It is unpacked (still short) so Salesforce's error code is read."""
    out = io.BytesIO()
    body = gzip.compress(b'[{"errorCode":"INVALIDJOBSTATE","message":"x"}]' + b" " * 200_000)
    reply = StreamReply(400, body, [("Content-Encoding", "gzip")])
    factory = FakeConnectionFactory([reply])  # type: ignore[list-item]
    answer = _http(factory).download(PATH, out, accept="text/csv", max_bytes=100)
    assert answer.status == 400
    assert answer.body.startswith(b'[{"errorCode":"INVALIDJOBSTATE"')
    assert len(answer.body) <= 64 * 1024
    assert out.getvalue() == b""


def test_a_broken_packed_error_answer_is_kept_as_it_came() -> None:
    out = io.BytesIO()
    reply = StreamReply(400, b"not gzip", [("Content-Encoding", "gzip")])
    factory = FakeConnectionFactory([reply])  # type: ignore[list-item]
    answer = _http(factory).download(PATH, out, accept="text/csv", max_bytes=100)
    assert (answer.status, answer.body) == (400, b"not gzip")


def test_one_refresh_on_401() -> None:
    tokens = FakeTokens()
    replies = [StreamReply(401, b"[]"), StreamReply(200, b"a\n1\n")]
    factory = FakeConnectionFactory(replies)  # type: ignore[arg-type]
    out = io.BytesIO()
    answer = _http(factory, tokens).download(PATH, out, accept="text/csv", max_bytes=100)
    assert answer.status == 200
    assert tokens.refreshes == 1
    assert factory.requests[1][3]["Authorization"] == f"Bearer {FRESH_TOKEN}"
    assert out.getvalue() == b"a\n1\n"


@pytest.mark.parametrize("path", ["/other/x", "/services/data/ bad"])
def test_bad_paths_never_leave(path: str) -> None:
    factory = FakeConnectionFactory([])
    with pytest.raises(ValueError, match="/services/"):
        _http(factory).download(path, io.BytesIO(), accept="text/csv", max_bytes=10)
    assert factory.requests == []
