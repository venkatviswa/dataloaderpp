"""INT-021: the HTTPS client behind HttpGet, HttpSend and HttpWrite (CON-02, CON-08)."""

import ssl

import pytest

from dataloaderpp.connectors.salesforce.transport import SalesforceHttp, instance_host
from dataloaderpp.core.signin import SalesforceHostError, SalesforceReplyError
from tests.unit._signin_fakes import (
    ACCESS_TOKEN,
    FRESH_TOKEN,
    INSTANCE_URL,
    FakeConnectionFactory,
    FakeReply,
    FakeTokens,
    json_reply,
)

CONTEXT = ssl.create_default_context()


def _http(
    factory: FakeConnectionFactory,
    tokens: FakeTokens | None = None,
    *,
    environ: dict[str, str] | None = None,
    max_reply_bytes: int = 1024,
) -> SalesforceHttp:
    return SalesforceHttp(
        INSTANCE_URL,
        tokens or FakeTokens(),
        CONTEXT,
        connection_factory=factory,
        environ=environ or {},
        max_reply_bytes=max_reply_bytes,
    )


@pytest.mark.parametrize(
    "url",
    [
        "https://synthetic.my.salesforce.com",
        "https://synthetic--uat.sandbox.my.salesforce.com",
        "https://na1.salesforce.com",
        "https://synthetic.lightning.force.com",
        "https://SYNTHETIC.my.salesforce.com/",
    ],
)
def test_salesforce_hosts_pass(url: str) -> None:
    assert instance_host(url).endswith((".salesforce.com", ".force.com"))


@pytest.mark.parametrize(
    "url",
    [
        "http://synthetic.my.salesforce.com",
        "https://synthetic.my.salesforce.com.example.invalid",
        "https://salesforce.com.example.invalid",
        "https://user:pw@synthetic.my.salesforce.com",
        "https://synthetic.my.salesforce.com:8443",
        "https://synthetic.my.salesforce.com/path",
        "https://example.invalid",
        "ftp://synthetic.my.salesforce.com",
    ],
)
def test_other_hosts_are_refused(url: str) -> None:
    with pytest.raises(SalesforceHostError):
        instance_host(url)


def test_get_sends_the_bearer_header_to_the_instance() -> None:
    factory = FakeConnectionFactory([json_reply({"ok": True})])
    reply = _http(factory).get("/services/data/")
    assert reply.status == 200
    [(method, url, body, headers)] = factory.requests
    assert (method, url, body) == ("GET", "/services/data/", None)
    assert headers["Authorization"] == f"Bearer {ACCESS_TOKEN}"
    assert headers["Accept"] == "application/json"
    [connection] = factory.connections
    assert connection.host == "synthetic-dev-ed.my.salesforce.com"
    assert factory.contexts == [CONTEXT]


def test_post_patch_and_send() -> None:
    factory = FakeConnectionFactory([json_reply({}), json_reply({}), json_reply({}, 201)])
    http = _http(factory)
    http.post("/services/data/v66.0/jobs/query", b"{}", content_type="application/json")
    http.patch("/services/data/v66.0/x", b"{}", content_type="application/json")
    reply = http.send(
        "POST", "/services/data/v66.0/composite", b"[]", headers=[("Sforce-Call-Options", "x")]
    )
    assert reply.status == 201
    methods = [request[0] for request in factory.requests]
    assert methods == ["POST", "PATCH", "POST"]
    assert factory.requests[0][3]["Content-Type"] == "application/json"
    assert factory.requests[2][3]["Sforce-Call-Options"] == "x"


def test_one_refresh_on_401() -> None:
    tokens = FakeTokens()
    factory = FakeConnectionFactory([FakeReply(401, b"[]"), json_reply({"ok": True})])
    reply = _http(factory, tokens).get("/services/data/")
    assert reply.status == 200
    assert tokens.refreshes == 1
    assert factory.requests[1][3]["Authorization"] == f"Bearer {FRESH_TOKEN}"


def test_second_401_is_returned_not_retried_forever() -> None:
    tokens = FakeTokens()
    factory = FakeConnectionFactory([FakeReply(401, b"[]"), FakeReply(401, b"[]")])
    reply = _http(factory, tokens).get("/services/data/")
    assert reply.status == 401
    assert tokens.refreshes == 1
    assert len(factory.requests) == 2


def test_redirect_is_not_followed() -> None:
    redirect = FakeReply(302, b"", [("Location", "https://example.invalid/steal")])
    factory = FakeConnectionFactory([redirect])
    reply = _http(factory).get("/services/data/")
    assert reply.status == 302
    assert len(factory.connections) == 1


@pytest.mark.parametrize(
    "path",
    ["services/data/", "/other/", "https://example.invalid/services/", "/services/\r\nX: y", ""],
)
def test_bad_paths_never_leave(path: str) -> None:
    factory = FakeConnectionFactory()
    with pytest.raises(ValueError, match="request path"):
        _http(factory).get(path)
    assert factory.requests == []


def test_reply_over_the_cap_is_refused() -> None:
    factory = FakeConnectionFactory([FakeReply(200, b"x" * 2048)])
    with pytest.raises(SalesforceReplyError) as caught:
        _http(factory, max_reply_bytes=1024).get("/services/data/")
    assert ACCESS_TOKEN not in str(caught.value)


def test_proxy_tunnels_to_the_instance() -> None:
    factory = FakeConnectionFactory([json_reply({})])
    environ = {"HTTPS_PROXY": "http://proxy.example.invalid:3128"}
    _http(factory, environ=environ).get("/services/data/")
    [connection] = factory.connections
    assert (connection.host, connection.port) == ("proxy.example.invalid", 3128)
    assert connection.tunnel is not None
    assert connection.tunnel[:2] == ("synthetic-dev-ed.my.salesforce.com", 443)


def test_no_proxy_skips_the_proxy() -> None:
    factory = FakeConnectionFactory([json_reply({})])
    environ = {
        "HTTPS_PROXY": "http://proxy.example.invalid:3128",
        "NO_PROXY": ".salesforce.com",
    }
    _http(factory, environ=environ).get("/services/data/")
    [connection] = factory.connections
    assert connection.host == "synthetic-dev-ed.my.salesforce.com"
    assert connection.tunnel is None


def test_repr_hides_the_token() -> None:
    http = _http(FakeConnectionFactory())
    assert ACCESS_TOKEN not in repr(http)


# INT-124: admins can find the app's calls, and Salesforce's warnings are logged


def test_every_request_names_the_app_in_call_options() -> None:
    factory = FakeConnectionFactory([json_reply({}), json_reply({}), json_reply({})])
    http = _http(factory)
    http.get("/services/data/")
    http.post("/services/data/v66.0/jobs/query", b"{}", content_type="application/json")
    http.send("PUT", "/services/data/v66.0/jobs/ingest/x/batches", b"", headers=[])
    for request in factory.requests:
        assert request[3]["Sforce-Call-Options"] == "client=DataLoaderPP"


def test_a_download_names_the_app_too() -> None:
    import io

    class Once(FakeReply):
        def read(self, amount: int | None = None) -> bytes:
            body, self.body = self.body, b""
            return body

    factory = FakeConnectionFactory([Once(200, b"a,b\n")])
    _http(factory).download(
        "/services/data/v66.0/jobs/ingest/x/successfulResults/",
        io.BytesIO(),
        accept="text/csv",
        max_bytes=100,
    )
    assert factory.requests[0][3]["Sforce-Call-Options"] == "client=DataLoaderPP"


def test_a_warning_header_is_logged_at_warning_level(caplog: pytest.LogCaptureFixture) -> None:
    warning = '299 - "This API version is deprecated and will be retired"'
    factory = FakeConnectionFactory([FakeReply(200, b"{}", [("Warning", warning)]), json_reply({})])
    http = _http(factory)
    with caplog.at_level("WARNING", logger="dataloaderpp.salesforce.transport"):
        http.get("/services/data/")
        http.get("/services/data/")
    [record] = [r for r in caplog.records if r.levelname == "WARNING"]
    assert record.getMessage() == "salesforce.warning"
    fields = record.dlpp_fields  # type: ignore[attr-defined]
    assert "deprecated" in fields["warning"]
    assert fields["path"] == "/services/data/"
