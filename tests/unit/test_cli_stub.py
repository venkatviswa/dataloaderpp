"""INT-001: the `dlpp` and `dataloaderpp` entry points start and say the app is not built yet."""

import importlib
from types import ModuleType

import pytest


def _cli() -> ModuleType:
    try:
        return importlib.import_module("dataloaderpp.cli.main")
    except ModuleNotFoundError:
        pytest.fail("dataloaderpp.cli.main is missing")


def test_main_prints_not_built_yet_and_returns_zero(capsys: pytest.CaptureFixture[str]) -> None:
    assert _cli().main([]) == 0
    assert "not built yet" in capsys.readouterr().out


def test_run_exits_with_main_status(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.argv", ["dlpp"])
    with pytest.raises(SystemExit) as exc:
        _cli().run()
    assert exc.value.code == 0
