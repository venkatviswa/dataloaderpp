"""INT-001, INT-081: the `dlpp` and `dataloaderpp` entry points start and print a welcome."""

import importlib
from types import ModuleType

import pytest


def _cli() -> ModuleType:
    try:
        return importlib.import_module("dataloaderpp.cli.main")
    except ModuleNotFoundError:
        pytest.fail("dataloaderpp.cli.main is missing")


def test_main_prints_the_welcome_and_returns_zero(capsys: pytest.CaptureFixture[str]) -> None:
    assert _cli().main([]) == 0
    out = capsys.readouterr().out
    assert "Salesforce data migration workbench" in out
    assert "not built yet" not in out


def test_run_exits_with_main_status(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.argv", ["dlpp"])
    with pytest.raises(SystemExit) as exc:
        _cli().run()
    assert exc.value.code == 0
