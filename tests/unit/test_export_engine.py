"""INT-019: clean CSV and Parquet export (PREP-09, LDS-04). The lineage column and columns
marked ``exclude_from_payload`` never leave; dates and date-times are written the way
Salesforce reads them; a failed export leaves no file."""

import hashlib
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import polars as pl
import pytest
from pydantic import TypeAdapter

from dataloaderpp.core.exports import (
    ExportColumnTypeError,
    ExportExistsError,
    ExportFolderMissingError,
    ExportFormat,
    ExportNoColumnsError,
)
from dataloaderpp.core.transforms import Operation
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.export import export_table
from dataloaderpp.engines.transforms import PAYLOAD_EXCLUDED_KEY, apply_operation

ADAPTER: TypeAdapter[Operation] = TypeAdapter(Operation)


def _table(path: Path, columns: dict[str, list[Any]], schema: dict[str, Any] | None = None) -> Path:
    rows = len(next(iter(columns.values())))
    types = {LINEAGE_COLUMN: pl.Int64, **(schema or dict.fromkeys(columns, pl.String))}
    pl.DataFrame({LINEAGE_COLUMN: list(range(1, rows + 1)), **columns}, schema=types).write_parquet(
        path
    )
    return path


def _in_paris(path: Path, column: str) -> None:
    """Convert a UTC column to Paris time with Polars' own zone data, which Windows runners
    have even without the tzdata package."""
    frame = pl.read_parquet(path)
    frame.with_columns(pl.col(column).dt.convert_time_zone("Europe/Paris")).write_parquet(path)


def _marked(tmp_path: Path, source: Path, columns: list[str]) -> Path:
    target = tmp_path / "marked.parquet"
    operation = ADAPTER.validate_python({"op": "exclude_from_payload", "columns": columns})
    apply_operation(source, target, tmp_path / "q.parquet", operation)
    return target


def test_csv_leaves_out_lineage_and_marked_columns(tmp_path: Path) -> None:
    source = _table(
        tmp_path / "t.parquet", {"Id": ["1", "2"], "Audit": ["a", "b"], "Name": ["Ann", "Bob"]}
    )
    marked = _marked(tmp_path, source, ["Audit"])
    target = tmp_path / "out.csv"
    result = export_table(marked, target, ExportFormat.CSV)
    assert target.read_bytes() == b"Id,Name\n1,Ann\n2,Bob\n"
    assert result.columns == ["Id", "Name"]
    assert (result.rows, result.columns_excluded) == (2, 1)
    assert result.sha256 == hashlib.sha256(target.read_bytes()).hexdigest()


def test_csv_formats_for_salesforce(tmp_path: Path) -> None:
    stamp = datetime(2024, 3, 10, 7, 0, 1, 250_000, tzinfo=UTC)
    source = _table(
        tmp_path / "t.parquet",
        {
            "Born": [date(1990, 1, 2), None],
            "Stamp": [stamp, None],
            "Price": [Decimal("12.50"), Decimal("-0.05")],
            "Active": [True, False],
            "Count": [3, None],
            "Note": ['He said "hi", then left', "line\nbreak"],
        },
        {
            "Born": pl.Date,
            "Stamp": pl.Datetime("us", "UTC"),
            "Price": pl.Decimal(38, 2),
            "Active": pl.Boolean,
            "Count": pl.Int64,
            "Note": pl.String,
        },
    )
    _in_paris(source, "Stamp")
    target = tmp_path / "out.csv"
    export_table(source, target, ExportFormat.CSV)
    text = target.read_bytes().decode("utf-8")
    assert text == (
        "Born,Stamp,Price,Active,Count,Note\n"
        '1990-01-02,2024-03-10T07:00:01.250Z,12.50,true,3,"He said ""hi"", then left"\n'
        ',,-0.05,false,,"line\nbreak"\n'
    )


def test_csv_is_utf8_without_a_byte_order_mark(tmp_path: Path) -> None:
    source = _table(tmp_path / "t.parquet", {"Name": ["Zoë Ångström"]})
    target = tmp_path / "out.csv"
    export_table(source, target, ExportFormat.CSV)
    content = target.read_bytes()
    assert not content.startswith(b"\xef\xbb\xbf")
    assert content.decode("utf-8") == "Name\nZoë Ångström\n"


def test_parquet_keeps_types_in_utc_and_no_app_metadata(tmp_path: Path) -> None:
    source = _table(
        tmp_path / "t.parquet",
        {"Stamp": [datetime(2024, 3, 10, 7, 0, tzinfo=UTC)], "Count": [1], "Secret": ["x"]},
        {"Stamp": pl.Datetime("us", "UTC"), "Count": pl.Int64, "Secret": pl.String},
    )
    _in_paris(source, "Stamp")
    marked = _marked(tmp_path, source, ["Secret"])
    target = tmp_path / "out.parquet"
    result = export_table(marked, target, ExportFormat.PARQUET)
    out = pl.read_parquet(target)
    assert out.columns == ["Stamp", "Count"]
    assert out.schema["Stamp"] == pl.Datetime("us", "UTC")
    assert out["Stamp"].dt.strftime("%Y-%m-%dT%H:%M%z").to_list() == ["2024-03-10T07:00+0000"]
    assert out.schema["Count"] == pl.Int64
    assert PAYLOAD_EXCLUDED_KEY not in pl.read_parquet_metadata(target)
    assert result.columns_excluded == 1


def test_date_time_without_a_zone_is_refused(tmp_path: Path) -> None:
    source = _table(
        tmp_path / "t.parquet",
        {"At": [datetime(2024, 1, 1, tzinfo=UTC).replace(tzinfo=None)]},
        {"At": pl.Datetime("us")},
    )
    target = tmp_path / "out.csv"
    with pytest.raises(ExportColumnTypeError) as caught:
        export_table(source, target, ExportFormat.CSV)
    assert caught.value.column == "At"
    assert not target.exists()


def test_nothing_left_to_export_is_refused(tmp_path: Path) -> None:
    source = _table(tmp_path / "t.parquet", {"Only": ["x"]})
    marked = _marked(tmp_path, source, ["Only"])
    target = tmp_path / "out.csv"
    with pytest.raises(ExportNoColumnsError):
        export_table(marked, target, ExportFormat.CSV)
    assert list(tmp_path.glob("*.csv*")) == []


def test_existing_file_is_kept_unless_overwrite(tmp_path: Path) -> None:
    source = _table(tmp_path / "t.parquet", {"A": ["1"]})
    target = tmp_path / "out.csv"
    target.write_bytes(b"keep me")
    with pytest.raises(ExportExistsError):
        export_table(source, target, ExportFormat.CSV)
    assert target.read_bytes() == b"keep me"
    export_table(source, target, ExportFormat.CSV, overwrite=True)
    assert target.read_bytes() == b"A\n1\n"


def test_missing_folder_is_refused(tmp_path: Path) -> None:
    source = _table(tmp_path / "t.parquet", {"A": ["1"]})
    with pytest.raises(ExportFolderMissingError):
        export_table(source, tmp_path / "nope" / "out.csv", ExportFormat.CSV)


def test_a_failed_write_leaves_no_partial_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _table(tmp_path / "t.parquet", {"A": ["1"]})
    target = tmp_path / "out.csv"

    def broken(self: pl.LazyFrame, file: Any, **kwargs: Any) -> None:
        Path(file).write_bytes(b"half")
        raise OSError("disk full")

    # The table streams to the file (INT-052), so the lazy writer is the one that fails.
    monkeypatch.setattr(pl.LazyFrame, "sink_csv", broken)
    with pytest.raises(OSError, match="disk full"):
        export_table(source, target, ExportFormat.CSV)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["t.parquet"]


@pytest.mark.parametrize("fmt", list(ExportFormat))
def test_same_table_gives_identical_bytes(tmp_path: Path, fmt: ExportFormat) -> None:
    source = _table(tmp_path / "t.parquet", {"A": ["1", "2"], "B": ["x", None]})
    first, second = tmp_path / f"1.{fmt.value}", tmp_path / f"2.{fmt.value}"
    export_table(source, first, fmt)
    export_table(source, second, fmt)
    assert first.read_bytes() == second.read_bytes()
