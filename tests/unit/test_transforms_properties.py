# Seeded random test data, not security: the cryptographic-random rule does not apply.
# ruff: noqa: S311
"""INT-015: property checks over seeded random tables (nulls, casts, dates, zones).

Uses the standard library's ``random`` with fixed seeds instead of a property-testing
package, so no new library is needed; each seed is a reproducible case.
"""

import random
import string
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import pytest
from pydantic import TypeAdapter

from dataloaderpp.core.transforms import Operation
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.transforms import apply_operation

ADAPTER: TypeAdapter[Operation] = TypeAdapter(Operation)
SEEDS = range(20)
ALPHABET = string.ascii_letters + string.digits + "  \t,.-'"


def _text(rng: random.Random) -> str | None:
    roll = rng.random()
    if roll < 0.15:
        return None
    if roll < 0.25:
        return ""
    return "".join(rng.choice(ALPHABET) for _ in range(rng.randint(1, 12)))


def _apply(
    tmp_path: Path, column: list[Any], op: dict[str, Any], dtype: Any = pl.String
) -> pl.DataFrame:
    source, target = tmp_path / "in.parquet", tmp_path / "out.parquet"
    pl.DataFrame(
        {LINEAGE_COLUMN: list(range(1, len(column) + 1)), "A": column},
        schema={LINEAGE_COLUMN: pl.Int64, "A": dtype},
    ).write_parquet(source)
    apply_operation(source, target, tmp_path / "q.parquet", ADAPTER.validate_python(op))
    return pl.read_parquet(target)


TEXT_OPS = [
    {"op": "trim", "columns": ["A"]},
    {"op": "collapse_whitespace", "columns": ["A"]},
    {"op": "change_case", "columns": ["A"], "case": "title"},
    {"op": "replace", "columns": ["A"], "find": ",", "replace_with": ";"},
    {"op": "regex_replace", "columns": ["A"], "pattern": "[0-9]", "replace_with": "#"},
]


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("op", TEXT_OPS, ids=[o["op"] for o in TEXT_OPS])
def test_text_operations_keep_rows_lineage_and_nulls(
    tmp_path: Path, seed: int, op: dict[str, Any]
) -> None:
    rng = random.Random(seed)
    column = [_text(rng) for _ in range(rng.randint(0, 40))]
    out = _apply(tmp_path, column, op)
    assert out.height == len(column)
    assert out[LINEAGE_COLUMN].to_list() == list(range(1, len(column) + 1))
    assert [v is None for v in out["A"].to_list()] == [v is None for v in column]


@pytest.mark.parametrize("seed", SEEDS)
def test_trim_is_idempotent(tmp_path: Path, seed: int) -> None:
    rng = random.Random(seed)
    column = [_text(rng) for _ in range(30)]
    once = _apply(tmp_path, column, TEXT_OPS[0])["A"].to_list()
    twice = _apply(tmp_path, once, TEXT_OPS[0])["A"].to_list()
    assert once == twice


@pytest.mark.parametrize("seed", SEEDS)
def test_integer_cast_round_trips_digits(tmp_path: Path, seed: int) -> None:
    rng = random.Random(seed)
    numbers = [rng.randint(-(2**62), 2**62) for _ in range(30)]
    column = [f"{n:+d}" if rng.random() < 0.3 else str(n) for n in numbers]
    cast = _apply(tmp_path, column, {"op": "cast", "columns": ["A"], "to": "integer"})
    assert cast["A"].to_list() == numbers
    back = _apply(tmp_path, numbers, {"op": "cast", "columns": ["A"], "to": "text"}, pl.Int64)
    assert back["A"].to_list() == [str(n) for n in numbers]


@pytest.mark.parametrize("seed", SEEDS)
def test_failures_plus_survivors_equal_input(tmp_path: Path, seed: int) -> None:
    rng = random.Random(seed)
    column = [str(rng.randint(0, 99)) if rng.random() < 0.6 else _text(rng) for _ in range(40)]
    source, target, quarantine = (
        tmp_path / "in.parquet",
        tmp_path / "out.parquet",
        tmp_path / "q.parquet",
    )
    pl.DataFrame(
        {LINEAGE_COLUMN: list(range(1, 41)), "A": column},
        schema={LINEAGE_COLUMN: pl.Int64, "A": pl.String},
    ).write_parquet(source)
    op = ADAPTER.validate_python(
        {"op": "cast", "columns": ["A"], "to": "integer", "on_error": "quarantine"}
    )
    result = apply_operation(source, target, quarantine, op)
    kept = pl.read_parquet(target)[LINEAGE_COLUMN].to_list()
    held = pl.read_parquet(quarantine)[LINEAGE_COLUMN].to_list() if quarantine.exists() else []
    assert sorted(kept + held) == list(range(1, 41))
    assert result.rows_out + result.rows_quarantined == 40


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("fmt", ["%Y-%m-%d", "%d/%m/%Y", "%m.%d.%Y", "%d %b %Y"])
def test_date_parse_then_format_returns_input(tmp_path: Path, seed: int, fmt: str) -> None:
    rng = random.Random(seed)
    days = [date(1900, 1, 1) + timedelta(days=rng.randint(0, 73000)) for _ in range(25)]
    column = [d.strftime(fmt) for d in days]
    out = _apply(tmp_path, column, {"op": "parse_date", "columns": ["A"], "formats": [fmt]})
    assert out["A"].to_list() == days


ZONES = ["UTC", "America/New_York", "Europe/Paris", "Asia/Kolkata", "Australia/Lord_Howe"]


def _again(tmp_path: Path, frame: pl.DataFrame, op: dict[str, Any]) -> pl.DataFrame:
    """Apply ``op`` to a frame as it is, so zone-aware values stay in Polars: turning them
    into Python datetimes needs the ``tzdata`` package on Windows."""
    source, target = tmp_path / "again.parquet", tmp_path / "again-out.parquet"
    frame.write_parquet(source)
    apply_operation(source, target, tmp_path / "q.parquet", ADAPTER.validate_python(op))
    return pl.read_parquet(target)


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("zone", ZONES)
def test_utc_to_zone_and_back_is_identity(tmp_path: Path, seed: int, zone: str) -> None:
    rng = random.Random(seed)
    stamps = [
        f"{rng.randint(1971, 2070)}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d} "
        f"{rng.randint(0, 23):02d}:{rng.randint(0, 59):02d}"
        for _ in range(25)
    ]
    utc = _apply(
        tmp_path,
        stamps,
        {
            "op": "parse_datetime",
            "columns": ["A"],
            "formats": ["%Y-%m-%d %H:%M"],
            "source_zone": "UTC",
        },
    )
    away = _again(tmp_path, utc, {"op": "convert_time_zone", "columns": ["A"], "to_zone": zone})
    back = _again(tmp_path, away, {"op": "convert_time_zone", "columns": ["A"], "to_zone": "UTC"})
    assert str(away["A"].dtype.time_zone) == zone  # type: ignore[attr-defined]
    assert back["A"].dt.epoch("us").to_list() == utc["A"].dt.epoch("us").to_list()
    assert back["A"].dt.strftime("%Y-%m-%d %H:%M").to_list() == stamps
