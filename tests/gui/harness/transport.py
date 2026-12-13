"""A fake network transport for GUI tests (GUI-02): reads only, never writes."""

from __future__ import annotations

from dataclasses import dataclass, field


class NonGetRequestError(AssertionError):
    """Raised when code under test tries anything but a GET."""


@dataclass(frozen=True, slots=True)
class FakeRequest:
    method: str
    url: str


@dataclass(frozen=True, slots=True)
class FakeResponse:
    status: int
    body: bytes = b""
    headers: tuple[tuple[str, str], ...] = ()


NOT_FOUND = FakeResponse(404)


@dataclass(slots=True)
class FakeTransport:
    """Answers GET from the routes it was given (404 otherwise) and refuses any other method.

    Every request is recorded; a refused one is also kept in ``refused``, and the fixture's
    teardown fails the test on any, even if the code under test swallowed the error.
    """

    requests: list[FakeRequest] = field(default_factory=list)
    refused: list[FakeRequest] = field(default_factory=list)
    routes: dict[str, FakeResponse] = field(default_factory=dict)

    def route(self, url: str, response: FakeResponse) -> None:
        self.routes[url] = response

    def send(self, method: str, url: str) -> FakeResponse:
        request = FakeRequest(method.upper(), url)
        self.requests.append(request)
        if request.method != "GET":
            self.refused.append(request)
            msg = f"{request.method} refused: GUI tests allow only GET requests"
            raise NonGetRequestError(msg)
        return self.routes.get(url, NOT_FOUND)

    def assert_nothing_refused(self) -> None:
        if self.refused:
            methods = ", ".join(sorted({r.method for r in self.refused}))
            count = len(self.refused)
            noun = "request" if count == 1 else "requests"
            msg = f"{count} {noun} other than GET were attempted ({methods})"
            raise NonGetRequestError(msg)
