"""Date and time rules shared by preflight and the serializers (INT-034, LDS-04).

ISO dates are always read; ``d/m/yyyy`` or ``m/d/yyyy`` (with ``/``, ``.`` or ``-``) only
when the date order says so. A date-time with ``Z`` or an offset becomes UTC; one without a
zone is read in the source time zone, and a local time that happens twice or never (DST) is
flagged, never guessed. Polars carries its own zone database, so no ``tzdata`` is needed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

import polars as pl
from polars.exceptions import ComputeError

from dataloaderpp.core.load_settings import DateOrder, TimeZoneUnknownError

#: How a UTC date-time is written to Salesforce (``yyyy-MM-ddTHH:mm:ss.SSSZ``) [S23].
UTC_FORMAT: Final = "%Y-%m-%dT%H:%M:%S%.3fZ"
DATE_FORMAT: Final = "%Y-%m-%d"
NAIVE_FORMAT: Final = "%Y-%m-%dT%H:%M:%S%.3f"

_ISO_DATE: Final = r"^(\d{4})-(\d{2})-(\d{2})$"
_LOCAL_DATE: Final = r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$"
_DATETIME: Final = (
    r"^(\d{4}-\d{2}-\d{2})T(\d{2}):(\d{2})(?::(\d{2})(?:\.(\d{1,9}))?)?"
    r"(Z|([+-])(\d{2}):?(\d{2}))?$"
)


def as_text(series: pl.Series) -> pl.Series:
    """A column's values as the text the export writes: booleans as ``true``/``false``,
    dates as ISO, zoned date-times as UTC, naive ones without a zone."""
    dtype = series.dtype
    if dtype == pl.String:
        return series
    if dtype == pl.Boolean:
        return pl.select(
            pl.when(series).then(pl.lit("true")).otherwise(pl.lit("false")).alias(series.name)
        ).to_series()
    if dtype == pl.Date:
        return series.dt.to_string(DATE_FORMAT)
    if isinstance(dtype, pl.Datetime):
        if dtype.time_zone is None:
            return series.dt.to_string(NAIVE_FORMAT)
        return series.dt.convert_time_zone("UTC").dt.to_string(UTC_FORMAT)
    return series.cast(pl.String, strict=False)


def check_time_zone(zone: str) -> None:
    """Raise ``TimeZoneUnknownError`` unless ``zone`` is in Polars' zone database."""
    try:
        pl.Series([None], dtype=pl.Datetime("us")).dt.replace_time_zone(zone)
    except ComputeError:
        raise TimeZoneUnknownError from None


def _to_date(year: pl.Expr, month: pl.Expr, day: pl.Expr) -> pl.Expr:
    text = pl.concat_str(year, month.str.zfill(2), day.str.zfill(2), separator="-")
    return text.str.strptime(pl.Date, DATE_FORMAT, strict=False)


def parse_date(text: pl.Expr, order: DateOrder) -> pl.Expr:
    """The date ``text`` holds, or null when it is not a date in ``order``."""
    trimmed = text.str.strip_chars()
    iso = trimmed.str.extract_groups(_ISO_DATE)
    result = _to_date(iso.struct.field("1"), iso.struct.field("2"), iso.struct.field("3"))
    if order is DateOrder.YMD:
        return result
    local = trimmed.str.extract_groups(_LOCAL_DATE)
    first, second, year = (local.struct.field(str(i)) for i in (1, 2, 3))
    day, month = (first, second) if order is DateOrder.DMY else (second, first)
    return pl.coalesce(result, _to_date(year, month, day))


@dataclass(frozen=True)
class DatetimeParts:
    """Expressions over one text column. ``utc`` is null whenever any flag is set."""

    utc: pl.Expr
    bad: pl.Expr
    no_zone: pl.Expr
    ambiguous: pl.Expr
    nonexistent: pl.Expr


def datetime_parts(text: pl.Expr, zone: str | None) -> DatetimeParts:
    """Read ``text`` as an ISO date-time; times without a zone are read in ``zone``."""
    trimmed = text.str.strip_chars()
    parts = trimmed.str.extract_groups(_DATETIME)

    def group(index: int) -> pl.Expr:
        return parts.struct.field(str(index))

    clock = pl.concat_str(
        group(1),
        pl.lit("T"),
        group(2),
        pl.lit(":"),
        group(3),
        pl.lit(":"),
        group(4).fill_null("00"),
    )
    micros = group(5).fill_null("0").str.pad_end(6, "0").str.slice(0, 6).cast(pl.Int64)
    naive = clock.str.strptime(pl.Datetime("us"), "%Y-%m-%dT%H:%M:%S", strict=False) + pl.duration(
        microseconds=micros
    )
    has_zone = group(6).is_not_null()
    offset_hours = group(8).cast(pl.Int32).fill_null(0)
    offset_minutes = group(9).cast(pl.Int32).fill_null(0)
    sign = pl.when(group(7) == "-").then(-1).otherwise(1)
    offset = sign * (offset_hours * 60 + offset_minutes)
    offset_ok = (offset_hours < 24) & (offset_minutes < 60)
    zoned = (naive - pl.duration(minutes=offset)).dt.replace_time_zone("UTC")

    present = trimmed.is_not_null()
    bad = present & (naive.is_null() | (has_zone & ~offset_ok)).fill_null(True)
    if zone is None:
        utc: pl.Expr = pl.when(has_zone & ~bad).then(zoned)
        no_zone = present & ~bad & ~has_zone
        never = pl.lit(False)
        return DatetimeParts(utc=utc, bad=bad, no_zone=no_zone, ambiguous=never, nonexistent=never)
    earliest = naive.dt.replace_time_zone(zone, ambiguous="earliest", non_existent="null")
    exact = naive.dt.replace_time_zone(zone, ambiguous="null", non_existent="null")
    local = present & ~bad & ~has_zone
    nonexistent = local & earliest.is_null()
    ambiguous = local & earliest.is_not_null() & exact.is_null()
    utc = pl.when(has_zone & ~bad).then(zoned).when(local).then(exact.dt.convert_time_zone("UTC"))
    return DatetimeParts(
        utc=utc, bad=bad, no_zone=pl.lit(False), ambiguous=ambiguous, nonexistent=nonexistent
    )


__all__ = [
    "DATE_FORMAT",
    "NAIVE_FORMAT",
    "UTC_FORMAT",
    "DatetimeParts",
    "as_text",
    "check_time_zone",
    "datetime_parts",
    "parse_date",
]
