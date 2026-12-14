"""INT-012: the desktop entry point. `--smoke` opens the window over a throwaway data folder
and exits 0, for the packaged smoke test (GUI-07) to call later."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from dataloaderpp.ui import app


def test_smoke_opens_and_exits_zero(
    qtbot: object, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DLPP_DATA_DIR", str(tmp_path / "data"))
    assert app.main(["--smoke"]) == 0
    assert app.LAST_NOTICE is None
    assert QApplication.instance() is not None


def test_unreadable_preferences_start_with_defaults_and_say_so(
    qtbot: object, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "data"
    data.mkdir()
    (data / "preferences.toml").write_text("theme = = broken", encoding="utf-8")
    monkeypatch.setenv("DLPP_DATA_DIR", str(data))
    assert app.main(["--smoke"]) == 0
    assert app.LAST_NOTICE is not None
    assert "preferences.toml" in app.LAST_NOTICE
    assert list(data.glob("preferences.toml.bak-*"))


def test_unknown_option_exits_two(qtbot: object) -> None:
    assert app.main(["--nope"]) == 2
