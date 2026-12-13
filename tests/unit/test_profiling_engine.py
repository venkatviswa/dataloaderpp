"""INT-011: the profiling engine counts exactly and labels anything sampled (EXP-03 to 06)."""

from pathlib import Path

import duckdb
import polars as pl
import pytest

from dataloaderpp.core.profiling import (
    ColumnFlag,
    InferredType,
    ProfileNotATableError,
    ProfileOptions,
)
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.profiling import profile_table

SECRETISH = "Canary Q. Personfield"


@pytest.fixture
def con() -> duckdb.DuckDBPyConnection:
    return duckdb.connect()


def _table(con, tmp_path: Path, columns: dict[str, list[str | None]], name: str = "t") -> Path:  # type: ignore[no-untyped-def]
    """Write a parsed-table Parquet file: lineage column plus text columns."""
    rows = len(next(iter(columns.values())))
    path = tmp_path / f"{name}.parquet"
    frame = pl.DataFrame(
        {LINEAGE_COLUMN: list(range(1, rows + 1)), **columns},
        schema={LINEAGE_COLUMN: pl.Int64, **dict.fromkeys(columns, pl.String)},
    )
    frame.write_parquet(path)
    return path


def _column(profile, name: str):  # type: ignore[no-untyped-def]
    return next(c for c in profile.columns if c.name == name)


def test_exact_counts_of_rows_nulls_and_blanks(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    path = _table(con, tmp_path, {"A": ["x", None, "", "  ", "y", "x"]})
    profile = profile_table(con, path, ProfileOptions())
    a = _column(profile, "A")
    assert profile.rows == 6
    assert (a.rows, a.nulls, a.blanks) == (6, 1, 2)
    assert (a.distinct, a.duplicates) == (2, 1)
    assert (a.min_length, a.max_length) == (1, 1)
    assert profile.method.kind == "exact"
    assert a.method.kind == "exact"


def test_lineage_column_left_out(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    path = _table(con, tmp_path, {"A": ["1"], "B": ["2"]})
    profile = profile_table(con, path, ProfileOptions())
    assert [c.name for c in profile.columns] == ["A", "B"]
    assert [c.position for c in profile.columns] == [1, 2]
    assert LINEAGE_COLUMN not in {c.name for c in profile.columns}


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        (["true", "False", "TRUE"], InferredType.BOOLEAN),
        (["001", "-2", "30"], InferredType.INTEGER),
        (["1.5", "2", "-0.25", "1e3"], InferredType.DECIMAL),
        (["2026-01-31", "2025-12-01"], InferredType.DATE),
        (["2026-01-31T10:00:00", "2026-01-31 23:59:59"], InferredType.DATETIME),
        (["abc", "12", "x"], InferredType.TEXT),
        ([None, "", " "], InferredType.EMPTY),
    ],
)
def test_type_inference(con, tmp_path: Path, values, expected) -> None:  # type: ignore[no-untyped-def]
    path = _table(con, tmp_path, {"A": values})
    a = _column(profile_table(con, path, ProfileOptions()), "A")
    assert a.inferred_type is expected
    assert ColumnFlag.MIXED_FORMAT not in a.flags


def test_mixed_format_flagged_with_share(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    path = _table(con, tmp_path, {"D": ["2026-01-01", "2026-01-02", "2026-01-03", "01/04/2026"]})
    d = _column(profile_table(con, path, ProfileOptions()), "D")
    assert d.inferred_type is InferredType.DATE
    assert d.type_share == 0.75
    assert ColumnFlag.MIXED_FORMAT in d.flags


def test_numeric_summary_and_date_range(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    path = _table(
        con,
        tmp_path,
        {
            "N": ["1", "2", "3", "4", None],
            "D": ["2026-03-01", "2025-01-15", None, "", "2026-01-01"],
        },
    )
    profile = profile_table(con, path, ProfileOptions())
    n = _column(profile, "N").numeric
    assert n is not None
    assert (n.minimum, n.maximum, n.mean) == (1.0, 4.0, 2.5)
    assert (n.p25, n.p50, n.p75) == (1.75, 2.5, 3.25)
    assert n.std == pytest.approx(1.2909944)
    d = _column(profile, "D")
    assert (d.earliest, d.latest) == ("2025-01-15", "2026-03-01")
    assert d.numeric is None


def test_top_values_only_when_asked(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    path = _table(con, tmp_path, {"C": ["b", SECRETISH, "a", "b", SECRETISH, "b"]})
    hidden = _column(profile_table(con, path, ProfileOptions()), "C")
    assert hidden.top_values == ()
    assert SECRETISH not in profile_table(con, path, ProfileOptions()).model_dump_json()
    shown = _column(
        profile_table(con, path, ProfileOptions(include_values=True, top_values=2)), "C"
    )
    assert [(v.value, v.count) for v in shown.top_values] == [("b", 3), (SECRETISH, 2)]


def test_flags(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    rows = 30
    path = _table(
        con,
        tmp_path,
        {
            "Empty": [None] * (rows - 1) + [""],
            "Const": ["same"] * rows,
            "Key": [f"K{i:04d}" for i in range(rows)],
            "SfId": [f"001A0000{i:07d}" for i in range(rows - 1)] + [None],
            "Free": [f"note number {i} here" for i in range(rows - 2)] + ["dup", "dup"],
            "Cat": ["a", "b", "c"] * 10,
        },
    )
    profile = profile_table(con, path, ProfileOptions())
    assert _column(profile, "Empty").flags == (ColumnFlag.ALL_NULL,)
    assert _column(profile, "Const").flags == (ColumnFlag.CONSTANT,)
    assert _column(profile, "Key").flags == (ColumnFlag.CANDIDATE_ID,)
    assert ColumnFlag.CANDIDATE_ID in _column(profile, "SfId").flags
    assert _column(profile, "Free").flags == (ColumnFlag.HIGH_CARDINALITY,)
    assert _column(profile, "Cat").flags == ()


def test_duplicate_rows_counted(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    path = _table(con, tmp_path, {"A": ["1", "1", "2", "1"], "B": ["x", "x", "x", "y"]})
    assert profile_table(con, path, ProfileOptions()).duplicate_rows == 1


def test_sampled_is_labelled_and_counts_stay_exact(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    rows = 5000
    values = [None if i % 10 == 0 else str(i % 700) for i in range(rows)]
    path = _table(con, tmp_path, {"A": values})
    options = ProfileOptions(sample_rows=1000)
    profile = profile_table(con, path, options)
    a = _column(profile, "A")
    assert profile.method.kind == "sampled"
    assert profile.method.sample_size == 1000
    assert a.method.sample_size == 1000
    assert (a.rows, a.nulls) == (rows, rows // 10)
    assert a.distinct <= 700
    again = profile_table(con, path, options)
    assert again == profile


def test_small_table_with_sample_size_is_exact(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    path = _table(con, tmp_path, {"A": ["1", "2"]})
    profile = profile_table(con, path, ProfileOptions(sample_rows=1000))
    assert profile.method.kind == "exact"


def test_awkward_column_names(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    path = _table(con, tmp_path, {'Na"me': ["a"], "with space": ["b"]})
    names = [c.name for c in profile_table(con, path, ProfileOptions()).columns]
    assert names == ['Na"me', "with space"]


def test_table_without_lineage_refused(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "plain.parquet"
    con.execute(f"COPY (SELECT 'a' AS A) TO '{path}' (FORMAT parquet)")
    with pytest.raises(ProfileNotATableError):
        profile_table(con, path, ProfileOptions())


def test_empty_table(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "empty.parquet"
    con.execute(
        f"COPY (SELECT 1::BIGINT AS __dlpp_row, 'a'::VARCHAR AS A WHERE false) "
        f"TO '{path}' (FORMAT parquet)"
    )
    profile = profile_table(con, path, ProfileOptions())
    a = _column(profile, "A")
    assert profile.rows == 0
    assert a.inferred_type is InferredType.EMPTY
    assert a.flags == ()
