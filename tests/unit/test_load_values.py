"""Date and time rules shared by preflight and the serializers (INT-034, LDS-04)."""

from __future__ import annotations

from collections.abc import Sequence

import polars as pl
import pytest

from dataloaderpp.core.load_settings import DateOrder, TimeZoneUnknownError
from dataloaderpp.engines.load_values import (
    UTC_FORMAT,
    check_time_zone,
    datetime_parts,
    parse_date,
)


def _dates(values: Sequence[str | None], order: DateOrder) -> list[str | None]:
    frame = pl.DataFrame({"v": values}, schema={"v": pl.String})
    out = frame.select(parse_date(pl.col("v"), order).dt.to_string("%Y-%m-%d"))
    return out.to_series().to_list()


def test_iso_dates_are_always_read() -> None:
    for order in DateOrder:
        assert _dates(["2026-12-31", " 2026-01-05 "], order) == ["2026-12-31", "2026-01-05"]


def test_day_first_and_month_first_only_when_asked() -> None:
    values = ["31/12/2026", "5.1.2026", "05-01-2026", "1/2/2026"]
    assert _dates(values, DateOrder.YMD) == [None, None, None, None]
    assert _dates(values, DateOrder.DMY) == ["2026-12-31", "2026-01-05", "2026-01-05", "2026-02-01"]
    assert _dates(values, DateOrder.MDY) == [None, "2026-05-01", "2026-05-01", "2026-01-02"]


@pytest.mark.parametrize(
    "value", ["31/02/2026", "2026-02-30", "12/31/26", "2026-13-01", "soon", ""]
)
def test_impossible_or_unclear_dates_are_not_read(value: str) -> None:
    assert _dates([value], DateOrder.DMY) == [None]


def _times(values: Sequence[str | None], zone: str | None) -> dict[str, list[object]]:
    frame = pl.DataFrame({"v": values}, schema={"v": pl.String})
    parts = datetime_parts(pl.col("v"), zone)
    out = frame.select(
        parts.utc.dt.to_string(UTC_FORMAT).alias("utc"),
        parts.bad.alias("bad"),
        parts.no_zone.alias("no_zone"),
        parts.ambiguous.alias("ambiguous"),
        parts.nonexistent.alias("nonexistent"),
    )
    return {name: out[name].to_list() for name in out.columns}


def test_times_with_a_zone_become_utc() -> None:
    got = _times(
        [
            "2026-07-01T12:00:00Z",
            "2026-07-01T12:00:00.5+05:30",
            "2026-07-01T12:00-0800",
            "2026-07-01T23:30:15.123456789-01:00",
        ],
        None,
    )
    assert got["utc"] == [
        "2026-07-01T12:00:00.000Z",
        "2026-07-01T06:30:00.500Z",
        "2026-07-01T20:00:00.000Z",
        "2026-07-02T00:30:15.123Z",
    ]
    assert got["bad"] == [False] * 4
    assert got["no_zone"] == [False] * 4


def test_times_without_a_zone_need_a_source_zone() -> None:
    got = _times(["2026-07-01T12:00:00"], None)
    assert got == {
        "utc": [None],
        "bad": [False],
        "no_zone": [True],
        "ambiguous": [False],
        "nonexistent": [False],
    }
    zoned = _times(["2026-07-01T12:00:00", "2026-01-15T09:30"], "America/New_York")
    assert zoned["utc"] == ["2026-07-01T16:00:00.000Z", "2026-01-15T14:30:00.000Z"]
    assert zoned["no_zone"] == [False, False]


def test_daylight_saving_gaps_and_repeats_are_flagged_never_guessed() -> None:
    got = _times(["2026-03-08T02:30:00", "2026-11-01T01:30:00"], "America/New_York")
    assert got["utc"] == [None, None]
    assert got["nonexistent"] == [True, False]
    assert got["ambiguous"] == [False, True]
    assert got["bad"] == [False, False]


@pytest.mark.parametrize(
    "value",
    ["2026-07-01", "2026-07-01T25:00:00Z", "2026-02-30T10:00:00Z", "noon", "2026-07-01 12:00:00Z"],
)
def test_bad_times(value: str) -> None:
    got = _times([value], "UTC")
    assert got["bad"] == [True]
    assert got["utc"] == [None]


def test_blank_is_neither_bad_nor_flagged() -> None:
    got = _times([None], "UTC")
    assert got["bad"] == [False]
    assert got["no_zone"] == [False]


def test_unknown_zone_is_refused_without_echoing_it() -> None:
    check_time_zone("Europe/London")
    with pytest.raises(TimeZoneUnknownError) as error:
        check_time_zone("Mars/Base")
    assert "Mars" not in error.value.message
