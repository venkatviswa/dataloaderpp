"""Read the org's ``/limits`` over the GET-only transport (INT-035, BUD-01).

Only the allocations the budget check reads are kept; Salesforce adds entries between
versions, so the rest are ignored, and a missing one stays "not checked". Error texts never
quote the response: an error body can carry a session ID or a client's app names.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Final

from dataloaderpp.connectors.salesforce.schema.client import HttpGet
from dataloaderpp.core.routing import (
    Allocation,
    LimitsAccessDeniedError,
    LimitsFetchError,
    LimitsResponseInvalidError,
    LimitValue,
    OrgLimits,
)
from dataloaderpp.core.schema import MIN_API_VERSION, ApiVersion, UnsupportedApiVersionError

MAX_LIMITS_BYTES: Final = 1024 * 1024


def _invalid() -> LimitsResponseInvalidError:
    return LimitsResponseInvalidError("Salesforce sent a limits response this app cannot read.")


def _count(entry: Mapping[str, object], key: str) -> int:
    value = entry.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise _invalid()
    return value


def parse_limits(body: bytes, read_at: datetime) -> OrgLimits:
    """The allocations in a ``/limits`` answer read at ``read_at``."""
    if len(body) > MAX_LIMITS_BYTES:
        raise LimitsResponseInvalidError(
            f"Salesforce sent a limits response that is too large ({len(body)} bytes)."
        )
    try:
        data = json.loads(body.decode("utf-8"))
    except UnicodeDecodeError, json.JSONDecodeError, RecursionError:
        raise _invalid() from None
    if not isinstance(data, Mapping):
        raise _invalid()
    values: dict[Allocation, LimitValue] = {}
    for allocation in Allocation:
        if allocation.value not in data:
            continue
        entry = data[allocation.value]
        if not isinstance(entry, Mapping):
            raise _invalid()
        values[allocation] = LimitValue(
            maximum=_count(entry, "Max"), remaining=_count(entry, "Remaining")
        )
    return OrgLimits(values=values, read_at=read_at)


def _now() -> datetime:
    return datetime.now(UTC)


class LimitsClient:
    """``LimitsSource`` over REST ``/limits`` for one API version."""

    def __init__(
        self, http: HttpGet, api_version: str, *, clock: Callable[[], datetime] = _now
    ) -> None:
        version = ApiVersion(api_version)
        if version < ApiVersion(MIN_API_VERSION):
            raise UnsupportedApiVersionError(
                f"API version {version} is older than the minimum supported version "
                f"{MIN_API_VERSION}."
            )
        self._http = http
        self._path = f"/services/data/v{version}/limits/"
        self._clock = clock

    def read_limits(self) -> OrgLimits:
        reply = self._http.get(self._path)
        if reply.status == 200:
            return parse_limits(reply.body, self._clock())
        if reply.status in (401, 403):
            raise LimitsAccessDeniedError(
                "Salesforce refused to show the org's limits to the signed-in user."
            )
        raise LimitsFetchError(f"Salesforce answered the limits request with HTTP {reply.status}.")


__all__ = ["MAX_LIMITS_BYTES", "LimitsClient", "parse_limits"]
