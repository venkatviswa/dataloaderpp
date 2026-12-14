"""INT-052: batched counts and a lighter depth for wide tables (EXP-03, §14).

Null and blank counts are computed for several columns per query and must equal what a
one-column table gives; duplicate rows are found by a whole-row hash first and must
equal an exact count. ``light`` keeps counts, types, distinct values, lengths and flags,
and skips numeric summaries, date ranges and top values; ``auto`` picks it above
``wide_columns``. The profile records its depth. Synthetic values only.
"""

import json
from pathlib import Path
from typing import Any

import duckdb
import polars as pl
import pytest
from pydantic import ValidationError

from dataloaderpp.cli.main import main
from dataloaderpp.core.profiling import DatasetProfile, ProfileOptions
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.profiling import COUNT_BATCH, profile_table

ROWS = 60


def _values(kind: int, i: int) -> str | None:
    match kind % 5:
        case 0:
            return f"A{i:05d}"
        case 1:
            return None if i % 7 == 0 else str(i % 9)
        case 2:
            return f"{i / 4:.2f}"
        case 3:
            return f"2026-01-{1 + i % 28:02d}"
        case _:
            return ["red", "green", " ", ""][i % 4]


def _table(tmp_path: Path, columns: int) -> Path:
    data: dict[str, Any] = {LINEAGE_COLUMN: list(range(1, ROWS + 1))}
    for c in range(columns):
        data[f"c{c:03d}"] = [_values(c, i) for i in range(ROWS)]
    schema = {LINEAGE_COLUMN: pl.Int64, **{f"c{c:03d}": pl.String for c in range(columns)}}
    path = tmp_path / f"t{columns}.parquet"
    pl.DataFrame(data, schema=schema).write_parquet(path)
    return path


@pytest.fixture
def con() -> duckdb.DuckDBPyConnection:
    return duckdb.connect()


def test_options_default_to_auto_at_100_columns() -> None:
    options = ProfileOptions()
    assert options.depth == "auto"
    assert options.wide_columns == 100
    with pytest.raises(ValidationError):
        ProfileOptions(depth="deep")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        ProfileOptions(wide_columns=0)


def test_auto_profiles_a_narrow_table_in_full(
    con: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    profile = profile_table(con, _table(tmp_path, 5), ProfileOptions())
    assert profile.depth == "full"
    numbers = profile.columns[2]
    assert numbers.numeric is not None
    dates = profile.columns[3]
    assert dates.earliest == "2026-01-01"


def test_auto_profiles_a_wide_table_light(con: duckdb.DuckDBPyConnection, tmp_path: Path) -> None:
    path = _table(tmp_path, 12)
    light = profile_table(con, path, ProfileOptions(wide_columns=10, include_values=True))
    assert light.depth == "light"
    assert all(c.numeric is None for c in light.columns)
    assert all(c.earliest is None and c.latest is None for c in light.columns)
    assert all(c.top_values == () for c in light.columns)
    full = profile_table(con, path, ProfileOptions(depth="full", include_values=True))
    assert full.depth == "full"
    assert any(c.numeric is not None for c in full.columns)
    kept = (
        "nulls",
        "blanks",
        "inferred_type",
        "type_share",
        "distinct",
        "duplicates",
        "min_length",
        "max_length",
        "mean_length",
        "flags",
    )
    for a, b in zip(light.columns, full.columns, strict=True):
        assert a.model_dump(include=set(kept)) == b.model_dump(include=set(kept))
    assert (light.rows, light.duplicate_rows) == (full.rows, full.duplicate_rows)


def test_light_can_be_asked_for_a_narrow_table(
    con: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    profile = profile_table(con, _table(tmp_path, 5), ProfileOptions(depth="light"))
    assert profile.depth == "light"
    assert all(c.numeric is None for c in profile.columns)


@pytest.mark.parametrize("columns", [1, COUNT_BATCH - 1, COUNT_BATCH, COUNT_BATCH + 1, 61])
def test_batched_counts_equal_one_column_alone(
    con: duckdb.DuckDBPyConnection, tmp_path: Path, columns: int
) -> None:
    """Each column profiled alone (a one-column table) gives the same numbers as the same
    column inside a wide table whose counts run in batches."""
    path = _table(tmp_path, columns)
    wide = profile_table(con, path, ProfileOptions(depth="full"))
    frame = pl.read_parquet(path)
    for column in wide.columns:
        alone = tmp_path / "alone.parquet"
        frame.select(LINEAGE_COLUMN, column.name).write_parquet(alone)
        single = profile_table(con, alone, ProfileOptions(depth="full")).columns[0]
        assert column.model_dump(exclude={"position"}) == single.model_dump(exclude={"position"})


def test_batched_counts_on_a_sample(con: duckdb.DuckDBPyConnection, tmp_path: Path) -> None:
    data: dict[str, Any] = {LINEAGE_COLUMN: list(range(1, 3001))}
    data |= {f"c{c}": [_values(c, i) for i in range(3000)] for c in range(30)}
    path = tmp_path / "big.parquet"
    pl.DataFrame(data).write_parquet(path)
    profile = profile_table(con, path, ProfileOptions(sample_rows=1000))
    assert profile.method.kind == "sampled"
    assert all(c.rows == 3000 for c in profile.columns)
    assert all(c.method.kind == "sampled" for c in profile.columns)


def test_a_profile_stored_before_depth_reads_as_full(
    con: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    stored = json.loads(profile_table(con, _table(tmp_path, 5), ProfileOptions()).model_dump_json())
    del stored["depth"]
    assert DatasetProfile.model_validate(stored).depth == "full"


def test_cli_profile_takes_a_depth(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    env = {"DLPP_DATA_DIR": str(tmp_path / "data")}
    assert main(["client", "create", "Acme"], environ=env) == 0
    assert main(["workspace", "create", "Q4", "--client", "Acme"], environ=env) == 0
    csv = tmp_path / "in.csv"
    csv.write_text("Id,Amount\nA1,10\nA2,20\n", encoding="utf-8")
    scope = ["--workspace", "Q4", "--client", "Acme"]
    capsys.readouterr()
    assert main(["--json", "import", str(csv), *scope], environ=env) == 0
    table = json.loads(capsys.readouterr().out)["result"]["table_id"]
    assert main(["--json", "profile", table, *scope, "--depth", "light"], environ=env) == 0
    result = json.loads(capsys.readouterr().out)["result"]
    assert result["depth"] == "light"
    assert main(["profile", table, *scope], environ=env) == 0
    assert "full" in capsys.readouterr().out.splitlines()[0]
    assert main(["--json", "profile", table, *scope, "--depth", "deep"], environ=env) != 0


def _rows(tmp_path: Path, rows: list[tuple[str | None, ...]]) -> Path:
    names = [f"c{c}" for c in range(len(rows[0]))]
    data: dict[str, Any] = {LINEAGE_COLUMN: list(range(1, len(rows) + 1))}
    data |= {name: [row[c] for row in rows] for c, name in enumerate(names)}
    schema = {LINEAGE_COLUMN: pl.Int64, **dict.fromkeys(names, pl.String)}
    path = tmp_path / "rows.parquet"
    pl.DataFrame(data, schema=schema).write_parquet(path)
    return path


def test_duplicate_rows_treat_nulls_alike_and_blanks_apart(
    con: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    rows: list[tuple[str | None, ...]] = [
        ("a", None, ""),
        ("a", None, ""),
        ("a", None, " "),
        ("b", "x", "y"),
        ("b", "x", "y"),
        ("b", "x", "y"),
        ("c", None, None),
    ]
    profile = profile_table(con, _rows(tmp_path, rows), ProfileOptions())
    assert profile.duplicate_rows == 3


@pytest.mark.parametrize("repeats", [0, 1, 10])
def test_duplicate_rows_in_a_wide_table(
    con: duckdb.DuckDBPyConnection, tmp_path: Path, repeats: int
) -> None:
    frame = pl.read_parquet(_table(tmp_path, COUNT_BATCH * 3))
    again = frame.head(repeats).with_columns(pl.col(LINEAGE_COLUMN) + ROWS)
    path = tmp_path / "repeats.parquet"
    pl.concat([frame, again]).write_parquet(path)
    assert profile_table(con, path, ProfileOptions()).duplicate_rows == repeats
