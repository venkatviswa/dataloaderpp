"""INT-002: the wheel probe reports each package's version and one call, and fails on a gap."""

import json
from collections.abc import Callable
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from tests.unit._spike import load_spike


class _FakeSeries:
    def __init__(self, values: list[int]) -> None:
        self._values = values

    def sum(self) -> int:
        return sum(self._values)


class _FakeFrame:
    def __init__(self, data: dict[str, list[int]]) -> None:
        self._data = data

    def __getitem__(self, key: str) -> _FakeSeries:
        return _FakeSeries(self._data[key])


class _FakeRelation:
    """DuckDB 2.0 relations have fetchall() but no fetchone() (found by the INT-002 CI run)."""

    def fetchall(self) -> list[tuple[int]]:
        return [(42,)]


class FileBackend:
    pass


FAKES: dict[str, object] = {
    "PySide6": SimpleNamespace(__version__="6.12.1"),
    "PySide6.QtCore": SimpleNamespace(qVersion=lambda: "6.12.1"),
    "polars": SimpleNamespace(__version__="2.2.0", DataFrame=_FakeFrame),
    "duckdb": SimpleNamespace(__version__="2.0.1", sql=lambda query: _FakeRelation()),
    "keyring": SimpleNamespace(__version__="25.7.0", get_keyring=FileBackend),
}


def _importer(missing: str | None = None) -> Callable[[str], object]:
    def import_module(name: str) -> object:
        if missing is not None and (name == missing or name.startswith(missing + ".")):
            raise ModuleNotFoundError(f"No module named {name!r}")
        return FAKES[name]

    return import_module


def _probe() -> ModuleType:
    return load_spike("probe_wheels")


def test_report_lists_version_and_check_for_each_package() -> None:
    report = _probe().probe(import_module=_importer())
    packages = report["packages"]
    assert set(packages) == {"PySide6", "polars", "duckdb", "keyring"}
    assert packages["PySide6"] == {
        "ok": True,
        "version": "6.12.1",
        "check": "Qt 6.12.1",
        "error": None,
    }
    assert packages["polars"]["check"] == "sum=6"
    assert packages["duckdb"]["check"] == "select=42"
    assert packages["keyring"]["check"] == "backend=FileBackend"
    assert report["python"].count(".") == 2
    assert report["platform"]


def test_missing_package_is_reported_and_others_still_run() -> None:
    report = _probe().probe(import_module=_importer(missing="duckdb"))
    duck = report["packages"]["duckdb"]
    assert duck["ok"] is False
    assert duck["version"] is None
    assert "duckdb" in duck["error"]
    assert report["packages"]["polars"]["ok"] is True


def test_main_writes_report_and_exits_one_on_gap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    probe = _probe()
    out = tmp_path / "probe.json"
    monkeypatch.setattr(probe, "_import_module", _importer(missing="keyring"))
    assert probe.main(["--out", str(out)]) == 1
    written = json.loads(out.read_text(encoding="utf-8"))
    assert written["packages"]["keyring"]["ok"] is False
    assert json.loads(capsys.readouterr().out) == written


def test_main_exits_zero_when_every_package_works(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    probe = _probe()
    monkeypatch.setattr(probe, "_import_module", _importer())
    assert probe.main([]) == 0
    assert json.loads(capsys.readouterr().out)["packages"]["polars"]["ok"] is True


def test_version_falls_back_to_package_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    probe = _probe()
    fakes = dict(FAKES)
    fakes["keyring"] = SimpleNamespace(get_keyring=FileBackend)
    monkeypatch.setattr(probe, "_distribution_version", lambda name: f"meta-{name}")
    report = probe.probe(import_module=fakes.__getitem__)
    assert report["packages"]["keyring"]["version"] == "meta-keyring"
