"""INT-052: the scale measurement script (§14) runs the real commands and reports numbers.

The small run is part of the gate. The four sizes from the review run only with
``-m benchmark`` on a developer machine; they are measurements, not CI gates.
"""

import importlib.util
import json
import os
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "measure_scale.py"
STAGES = ("import", "profile", "recipe", "export")


@pytest.fixture(scope="module")
def script() -> ModuleType:
    if not SCRIPT.is_file():
        pytest.fail("scripts/measure_scale.py is missing")
    spec = importlib.util.spec_from_file_location("_measure_scale", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["_measure_scale"] = module
    spec.loader.exec_module(module)
    return module


def _check(report: dict[str, object], rows: int, columns: int) -> None:
    assert report["rows"] == rows
    assert report["columns"] == columns
    assert report["imported_rows"] == rows
    assert report["failed_stage"] is None
    stages = report["stages"]
    assert isinstance(stages, dict)
    assert tuple(stages) == STAGES
    for stage in stages.values():
        assert stage["seconds"] >= 0
        if sys.platform == "win32":  # no os.wait4 on Windows (INT-067)
            assert stage["peak_memory_mb"] is None
        else:
            assert stage["peak_memory_mb"] > 0


@pytest.mark.slow
def test_small_run_reports_every_stage(script: ModuleType, tmp_path: Path) -> None:
    out = tmp_path / "report.json"
    assert script.main(["--rows", "500", "--columns", "12", "--out", str(out)]) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    _check(report, 500, 12)
    assert set(report) == {
        "rows",
        "columns",
        "csv_mb",
        "imported_rows",
        "build_seconds",
        "stages",
        "failed_stage",
        "workspace_mb",
        "platform",
        "cpus",
        "python",
    }


def test_the_csv_has_the_planned_mix(script: ModuleType, tmp_path: Path) -> None:
    import polars as pl

    path = tmp_path / "in.csv"
    script.build_csv(path, rows=200, columns=12)
    frame = pl.read_csv(path, infer_schema=False)
    assert frame.shape == (200, 12)
    assert frame.columns[0] == "c01"
    assert frame["c01"].n_unique() == 200


def test_a_failed_stage_keeps_the_ones_before(
    script: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = script._run

    def run(command: list[str], env: dict[str, str]) -> object:
        if "recipe" in command:
            raise script.StageFailedError(-9, 1.0, 50.0)
        return real(command, env)

    monkeypatch.setattr(script, "_run", run)
    out = tmp_path / "report.json"
    assert script.main(["--rows", "300", "--columns", "10", "--out", str(out)]) == 1
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["failed_stage"] == "recipe"
    assert tuple(report["stages"]) == ("import", "profile", "recipe")
    assert report["stages"]["recipe"]["exit_code"] == -9


@pytest.mark.benchmark
@pytest.mark.parametrize(
    ("rows", "columns"),
    [(100_000, 30), (1_000_000, 30), (5_000_000, 50), (1_000_000, 300)],
)
def test_review_sizes(script: ModuleType, tmp_path: Path, rows: int, columns: int) -> None:
    out = Path(os.environ.get("DLPP_BENCH_DIR", tmp_path)) / f"scale-{rows}x{columns}.json"
    script.main(["--rows", str(rows), "--columns", str(columns), "--out", str(out)])
    _check(json.loads(out.read_text(encoding="utf-8")), rows, columns)
