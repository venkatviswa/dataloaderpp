"""INT-035: read ``/limits`` over the GET-only transport (BUD-01). Synthetic answers only."""

import datetime as dt
import json
from pathlib import Path

import pytest

from dataloaderpp.connectors.salesforce.limits import LimitsClient, parse_limits
from dataloaderpp.connectors.salesforce.schema.client import HttpReply
from dataloaderpp.core.routing import (
    Allocation,
    LimitsAccessDeniedError,
    LimitsFetchError,
    LimitsResponseInvalidError,
    LimitValue,
)
from dataloaderpp.core.schema import UnsupportedApiVersionError

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "limits"
NOW = dt.datetime(2026, 12, 13, 12, 0, tzinfo=dt.UTC)


class FakeHttp:
    def __init__(self, reply: HttpReply) -> None:
        self.reply = reply
        self.paths: list[str] = []

    def get(self, path: str) -> HttpReply:
        self.paths.append(path)
        return self.reply


def _body(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def test_parse_reads_the_four_allocations_and_ignores_the_rest() -> None:
    limits = parse_limits(_body("limits.json"), NOW)
    assert limits.read_at == NOW
    assert limits.values == {
        Allocation.DAILY_API_REQUESTS: LimitValue(maximum=100_000, remaining=92_000),
        Allocation.DAILY_BULK_API_BATCHES: LimitValue(maximum=15_000, remaining=14_800),
        Allocation.DAILY_BULK_V2_QUERY_JOBS: LimitValue(maximum=10_000, remaining=9_990),
        Allocation.DAILY_BULK_V2_QUERY_FILE_STORAGE_MB: LimitValue(
            maximum=976_562, remaining=976_562
        ),
    }


def test_missing_allocation_is_left_out() -> None:
    limits = parse_limits(_body("limits-partial.json"), NOW)
    assert set(limits.values) == {Allocation.DAILY_API_REQUESTS}
    assert limits.get(Allocation.DAILY_BULK_API_BATCHES) is None
    assert limits.get(Allocation.DAILY_API_REQUESTS) == LimitValue(maximum=15_000, remaining=600)


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        b"\xff\xfe",
        b"[]",
        json.dumps({"DailyApiRequests": [1, 2]}).encode(),
        json.dumps({"DailyApiRequests": {"Max": "100", "Remaining": 5}}).encode(),
        json.dumps({"DailyApiRequests": {"Max": 100}}).encode(),
        json.dumps({"DailyApiRequests": {"Max": -1, "Remaining": 0}}).encode(),
        json.dumps({"DailyApiRequests": {"Max": True, "Remaining": 0}}).encode(),
        json.dumps({"DailyApiRequests": {"Max": 1.5, "Remaining": 0}}).encode(),
    ],
)
def test_malformed_answers_are_refused_without_quoting_them(body: bytes) -> None:
    with pytest.raises(LimitsResponseInvalidError) as error:
        parse_limits(body, NOW)
    assert "100" not in error.value.message


def test_oversized_answer_is_refused() -> None:
    with pytest.raises(LimitsResponseInvalidError):
        parse_limits(b" " * (1024 * 1024 + 1), NOW)


def test_client_reads_the_versioned_path() -> None:
    http = FakeHttp(HttpReply(200, _body("limits.json")))
    client = LimitsClient(http, "62.0", clock=lambda: NOW)
    limits = client.read_limits()
    assert http.paths == ["/services/data/v62.0/limits/"]
    assert limits.read_at == NOW
    assert limits.get(Allocation.DAILY_API_REQUESTS) == LimitValue(
        maximum=100_000, remaining=92_000
    )


def test_client_clock_defaults_to_now_in_utc() -> None:
    client = LimitsClient(FakeHttp(HttpReply(200, b"{}")), "62.0")
    read_at = client.read_limits().read_at
    assert read_at.tzinfo is not None
    assert abs(dt.datetime.now(dt.UTC) - read_at) < dt.timedelta(minutes=1)


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (401, LimitsAccessDeniedError),
        (403, LimitsAccessDeniedError),
        (404, LimitsFetchError),
        (500, LimitsFetchError),
        (503, LimitsFetchError),
    ],
)
def test_http_failures_map_to_typed_errors(status: int, error: type[Exception]) -> None:
    secret = b'{"message":"Session expired for 00D000000000001!SECRETSESSION"}'
    client = LimitsClient(FakeHttp(HttpReply(status, secret)), "62.0", clock=lambda: NOW)
    with pytest.raises(error) as raised:
        client.read_limits()
    assert "SECRET" not in str(raised.value)


def test_client_refuses_an_old_api_version() -> None:
    with pytest.raises(UnsupportedApiVersionError):
        LimitsClient(FakeHttp(HttpReply(200, b"{}")), "29.0")
