# Seeded random test data, not security: the cryptographic-random rule does not apply.
# ruff: noqa: S311
"""INT-053: run one operation through the old eager engine and the streaming engine and
compare everything a caller can see: the result counts, the output table and its marks,
the quarantine file (or its absence) and any error."""

from __future__ import annotations

import json
import random
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import polars as pl
from pydantic import TypeAdapter

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.transforms import Operation
from dataloaderpp.engines import transforms
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from tests.unit import _eager_transforms as eager

ADAPTER: TypeAdapter[Operation] = TypeAdapter(Operation)
WORDS = ["Ana", " Ben ", "carla", "DAVID  lee", "", "Émile", "zoë", "x,y", "a-b c", "7", "+12"]
ZONES = ["UTC", "Europe/Paris", "America/New_York"]


@dataclass(frozen=True)
class Seen:
    """What one engine produced."""

    result: Any
    table: pl.DataFrame | None
    marks: list[str]
    quarantine: pl.DataFrame | None
    quarantine_marks: list[str]
    error: tuple[type[BaseException], str, tuple[Any, ...]] | None


def operation(op: dict[str, Any]) -> Operation:
    return ADAPTER.validate_python(op)


def _word(rng: random.Random) -> str | None:
    return None if rng.random() < 0.12 else rng.choice(WORDS)


def table(seed: int, rows: int = 60) -> pl.DataFrame:
    """A table with text, numbers, dates, zoned times and repeated rows; nulls everywhere
    but the lineage column."""
    rng = random.Random(seed)
    records: list[dict[str, Any]] = []
    for _ in range(rows):
        if records and rng.random() < 0.3:
            copy = dict(rng.choice(records))
            if rng.random() < 0.4:  # a near copy: same key, one value differs
                copy["Note"] = _word(rng)
            records.append(copy)
            continue
        day = date(2024, 1, 1) + timedelta(days=rng.randint(0, 400))
        records.append(
            {
                "Key": None if rng.random() < 0.08 else rng.randint(1, 8),
                "Code": None if rng.random() < 0.08 else rng.choice(["A", "B", "C"]),
                "Name": _word(rng),
                "Note": _word(rng),
                "Amount": None
                if rng.random() < 0.15
                else rng.choice(["12", " 7 ", "1.5", "n/a", "+3", "-4", "1,234.50", "", "2.25"]),
                "Flag": None
                if rng.random() < 0.15
                else rng.choice(["yes", "No", "TRUE", "0", "maybe", ""]),
                "Day": None
                if rng.random() < 0.15
                else rng.choice([day.isoformat(), day.strftime("%d/%m/%Y"), "31/02/2024", ""]),
                "When": None
                if rng.random() < 0.15
                else rng.choice(
                    ["2024-03-31 02:30:00", "2024-10-27 02:30:00", "2024-06-01 12:00:00", "bad"]
                ),
                "Score": None if rng.random() < 0.1 else rng.randint(-5, 50),
                "Seen": None
                if rng.random() < 0.1
                else datetime(2024, 1, 1, tzinfo=UTC).replace(tzinfo=None)
                + timedelta(hours=rng.randint(0, 5000)),
            }
        )
    frame = pl.DataFrame(
        records,
        schema={
            "Key": pl.Int64,
            "Code": pl.String,
            "Name": pl.String,
            "Note": pl.String,
            "Amount": pl.String,
            "Flag": pl.String,
            "Day": pl.String,
            "When": pl.String,
            "Score": pl.Int64,
            "Seen": pl.Datetime("us"),
        },
    ).with_columns(pl.col("Seen").dt.replace_time_zone("UTC").alias("Zoned"))
    return frame.select(
        pl.int_range(1, frame.height + 1, dtype=pl.Int64).alias(LINEAGE_COLUMN), pl.all()
    )


def write(frame: pl.DataFrame, path: Path, marks: tuple[str, ...] = ()) -> Path:
    metadata = {transforms.PAYLOAD_EXCLUDED_KEY: json.dumps(list(marks))}
    frame.write_parquet(path, metadata=metadata if marks else None)
    return path


def _seen(run: Any, source: Path, folder: Path, op: Operation, **extra: Any) -> Seen:
    folder.mkdir(parents=True, exist_ok=True)
    target, quarantine = folder / "out.parquet", folder / "q.parquet"
    try:
        result = run(source, target, quarantine, op, **extra)
    except DataLoaderError as error:
        fields = tuple(getattr(error, name, None) for name in ("code", "count", "rows", "column"))
        return Seen(None, None, [], None, [], (type(error), error.message, fields))
    table = pl.read_parquet(target)
    held = pl.read_parquet(quarantine) if quarantine.exists() else None
    return Seen(
        result,
        table,
        transforms.payload_excluded(target),
        held,
        transforms.payload_excluded(quarantine) if held is not None else [],
        None,
    )


def compare(
    tmp_path: Path,
    source: Path,
    op: Operation,
    *,
    con: duckdb.DuckDBPyConnection | None = None,
) -> Seen:
    """Run ``op`` on ``source`` with both engines; fail unless they agree. Returns what the
    streaming engine produced."""
    old = _seen(eager.apply_operation, source, tmp_path / "eager", op)
    extra = {} if con is None else {"con": con}
    new = _seen(transforms.apply_operation, source, tmp_path / "stream", op, **extra)
    assert new.error == old.error
    assert new.result == old.result
    if old.table is not None:
        assert new.table is not None
        assert new.table.schema == old.table.schema
        assert new.table.equals(old.table, null_equal=True)
    assert new.marks == old.marks
    if old.quarantine is None:
        assert new.quarantine is None
    else:
        assert new.quarantine is not None
        assert new.quarantine.schema == old.quarantine.schema
        assert new.quarantine.equals(old.quarantine, null_equal=True)
    assert new.quarantine_marks == old.quarantine_marks
    return new
