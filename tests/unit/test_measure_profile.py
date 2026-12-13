"""INT-011: the 1M-row measurement script reports numbers only (§14 dataset scale)."""

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "measure_profile.py"


@pytest.fixture(scope="module")
def script() -> ModuleType:
    if not SCRIPT.is_file():
        pytest.fail("scripts/measure_profile.py is missing")
    spec = importlib.util.spec_from_file_location("_measure_profile", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["_measure_profile"] = module
    spec.loader.exec_module(module)
    return module


def test_small_run_writes_a_numbers_only_report(script: ModuleType, tmp_path: Path) -> None:
    out = tmp_path / "report.json"
    assert script.main(["--rows", "2000", "--columns", "30", "--out", str(out)]) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["rows"] == 2000
    assert report["columns"] == 30
    assert report["profiled_rows"] == 2000
    assert report["profiled_columns"] == 30
    assert report["seconds"] >= 0
    assert report["peak_memory_mb"] > 0
    assert report["method"] == "exact"
    assert set(report) == {
        "rows",
        "columns",
        "profiled_rows",
        "profiled_columns",
        "method",
        "build_seconds",
        "seconds",
        "peak_memory_mb",
        "platform",
        "python",
        "duckdb",
    }


def test_table_has_the_planned_mix(script: ModuleType, tmp_path: Path) -> None:
    path = tmp_path / "t.parquet"
    script.build_table(path, rows=300, columns=30)
    import polars as pl

    frame = pl.read_parquet(path)
    assert frame.width == 31
    assert frame.columns[0] == "__dlpp_row"
    assert all(dtype == pl.String for dtype in frame.dtypes[1:])
