"""INT-048, GUI-02: the fake transport answers reads and refuses everything else."""

from __future__ import annotations

import contextlib

import pytest

from tests.gui.harness.transport import FakeRequest, FakeResponse, FakeTransport, NonGetRequestError

URL = "https://example.invalid/services/data/v66.0/sobjects"


def test_get_is_answered_from_the_routes() -> None:
    transport = FakeTransport()
    transport.route(URL, FakeResponse(200, b"{}"))
    assert transport.send("GET", URL) == FakeResponse(200, b"{}")
    assert transport.requests == [FakeRequest("GET", URL)]


def test_get_without_a_route_is_404() -> None:
    transport = FakeTransport()
    assert transport.send("GET", URL).status == 404


def test_lower_case_get_is_a_get() -> None:
    transport = FakeTransport()
    assert transport.send("get", URL).status == 404
    assert transport.requests == [FakeRequest("GET", URL)]


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE", "post", "HEAD"])
def test_any_other_method_is_refused_and_recorded(method: str) -> None:
    transport = FakeTransport()
    with pytest.raises(NonGetRequestError, match="only GET"):
        transport.send(method, URL)
    assert transport.refused == [FakeRequest(method.upper(), URL)]


def test_teardown_check_fails_on_a_refusal_the_code_swallowed() -> None:
    transport = FakeTransport()
    with contextlib.suppress(NonGetRequestError):  # the code under test swallowed it
        transport.send("POST", URL)
    with pytest.raises(NonGetRequestError, match="1 request"):
        transport.assert_nothing_refused()


def test_teardown_check_passes_after_reads_only() -> None:
    transport = FakeTransport()
    transport.send("GET", URL)
    transport.assert_nothing_refused()


def test_the_fixture_is_a_fresh_transport(fake_transport: FakeTransport) -> None:
    assert fake_transport.requests == []
    assert fake_transport.refused == []
