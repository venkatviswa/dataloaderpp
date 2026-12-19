"""INT-085: pick a CSV's encoding in the app, so a Windows-encoded file imports without the CLI.

Venkat, Dec 16 (14:25Z), on the cp1252 test file that only the CLI could import: "Add the
picker". The picker offers the encodings `dlpp import --encoding` reads, and only when the
file isn't UTF-8, so a UTF-8 file imports in one step as before.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import QComboBox, QDialogButtonBox, QLabel, QPlainTextEdit
from pytestqt.qtbot import QtBot

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.imports import CsvEncodingError
from dataloaderpp.core.preferences import Encoding
from dataloaderpp.core.preview import GridQuery
from dataloaderpp.ui import encoding_view
from dataloaderpp.ui.encoding_dialog import EncodingDialog
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from tests.gui.conftest import wait_for_import
from tests.gui.harness.services import FakeServices
from tests.gui.test_home import presenter, window  # noqa: F401 - Home with imports

WINDOWS_CSV = "Name;City;Notes\nMüller GmbH;Köln;Café, 5 €\nSørensen A/S;Århus;naïve\n"


@pytest.fixture
def windows_file(tmp_path: Path) -> Path:
    path = tmp_path / "Accounts cp1252.csv"
    path.write_bytes(WINDOWS_CSV.encode("cp1252"))
    return path


@pytest.fixture
def utf8_file(tmp_path: Path) -> Path:
    path = tmp_path / "Accounts.csv"
    path.write_text(WINDOWS_CSV, encoding="utf-8")
    return path


def _cells(fake_services: FakeServices, shell: ShellPresenter) -> list[str]:
    workspace = shell.open_workspace_id
    assert workspace is not None
    scope = shell.active_client
    choice = next(
        t
        for t in fake_services.previews.tables(workspace, active_client=scope)
        if t.rows is not None
    )
    table = fake_services.previews.open(workspace, choice.artifact_id, active_client=scope)
    page = table.page(GridQuery(limit=10))
    return [value for row in page.rows for value in row if value is not None]


# The choices and the preview, without Qt.


def test_the_choices_are_the_encodings_the_cli_reads() -> None:
    assert [c.encoding for c in encoding_view.CHOICES] == list(Encoding)
    labels = {c.encoding: c.label for c in encoding_view.CHOICES}
    assert labels[Encoding.CP1252] == "Windows (cp1252)"
    assert encoding_view.FIRST_PICK is Encoding.CP1252


def test_the_preview_shows_the_first_lines_as_each_encoding_reads_them(windows_file: Path) -> None:
    as_windows = encoding_view.preview(windows_file, Encoding.CP1252)
    assert as_windows.splitlines()[1] == "Müller GmbH;Köln;Café, 5 €"
    as_utf8 = encoding_view.preview(windows_file, Encoding.UTF8)
    assert "Müller" not in as_utf8
    assert "�" in as_utf8


def test_the_preview_reads_a_few_lines_only(tmp_path: Path) -> None:
    long = tmp_path / "long.csv"
    long.write_text("".join(f"row {n}\n" for n in range(1000)), encoding="utf-8")
    assert (
        len(encoding_view.preview(long, Encoding.UTF8).splitlines()) == encoding_view.PREVIEW_LINES
    )


# The presenter.


def test_a_file_that_isnt_utf8_is_refused_before_a_workspace_is_made(
    presenter: ShellPresenter,  # noqa: F811 - the fixture imported above
    fake_services: FakeServices,
    windows_file: Path,
) -> None:
    with pytest.raises(CsvEncodingError):
        presenter.quick_import(windows_file)
    assert fake_services.workspaces.list(presenter.active_client) == []
    assert presenter.open_workspace_id is None


def test_the_picked_encoding_imports_the_file(
    presenter: ShellPresenter,  # noqa: F811 - the fixture imported above
    fake_services: FakeServices,
    windows_file: Path,
) -> None:
    result = presenter.quick_import(windows_file, encoding=Encoding.CP1252)
    assert result.rows == 2
    cells = _cells(fake_services, presenter)
    assert "Müller GmbH" in cells
    assert "Århus" in cells


def test_a_wrong_pick_is_refused_and_leaves_no_workspace(
    presenter: ShellPresenter,  # noqa: F811 - the fixture imported above
    fake_services: FakeServices,
    tmp_path: Path,
) -> None:
    path = tmp_path / "wide.csv"
    path.write_bytes("Name\nZoë\n".encode("utf-16"))
    with pytest.raises(DataLoaderError):
        presenter.quick_import(path, encoding=Encoding.UTF8)
    assert fake_services.workspaces.list(presenter.active_client) == []


# The dialog.


def test_the_dialog_opens_on_windows_and_shows_the_file(qtbot: QtBot, windows_file: Path) -> None:
    dialog = EncodingDialog(windows_file)
    qtbot.addWidget(dialog)
    box = dialog.findChild(QComboBox, "encodingBox")
    assert box is not None
    assert [box.itemText(i) for i in range(box.count())] == [c.label for c in encoding_view.CHOICES]
    assert dialog.encoding() is Encoding.CP1252
    note = dialog.findChild(QLabel, "encodingNote")
    assert note is not None
    assert "Accounts cp1252.csv" in note.text()
    assert "UTF-8" in note.text()
    preview = dialog.findChild(QPlainTextEdit, "encodingPreview")
    assert preview is not None
    assert preview.isReadOnly()
    assert "Müller GmbH" in preview.toPlainText()


def test_changing_the_encoding_redraws_the_preview(qtbot: QtBot, windows_file: Path) -> None:
    dialog = EncodingDialog(windows_file)
    qtbot.addWidget(dialog)
    box = dialog.findChild(QComboBox, "encodingBox")
    preview = dialog.findChild(QPlainTextEdit, "encodingPreview")
    assert box is not None
    assert preview is not None
    box.setCurrentIndex(list(Encoding).index(Encoding.UTF8))
    assert dialog.encoding() is Encoding.UTF8
    assert "Müller" not in preview.toPlainText()


def test_the_dialog_says_import_and_cancel(qtbot: QtBot, windows_file: Path) -> None:
    dialog = EncodingDialog(windows_file)
    qtbot.addWidget(dialog)
    buttons = dialog.findChild(QDialogButtonBox, "encodingButtons")
    assert buttons is not None
    ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
    assert ok is not None
    assert ok.text() == "Import"


# The window.


def test_a_file_that_isnt_utf8_asks_for_its_encoding_and_imports(
    qtbot: QtBot,
    window: MainWindow,  # noqa: F811 - the fixture imported above
    presenter: ShellPresenter,  # noqa: F811 - the fixture imported above
    windows_file: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[Path] = []

    def pick(path: Path) -> Encoding:
        asked.append(path)
        return Encoding.CP1252

    monkeypatch.setattr(window, "ask_file", lambda: windows_file)
    monkeypatch.setattr(window, "ask_encoding", pick)
    window._quick_import()
    wait_for_import(qtbot, window)
    assert asked == [windows_file]
    assert presenter.open_workspace_name == "Accounts cp1252"
    assert window.current_page() == "data"
    assert "Imported 2 rows" in window.statusBar().currentMessage()


def test_a_utf8_file_never_asks(
    qtbot: QtBot,
    window: MainWindow,  # noqa: F811 - the fixture imported above
    presenter: ShellPresenter,  # noqa: F811 - the fixture imported above
    utf8_file: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[Path] = []
    monkeypatch.setattr(window, "ask_file", lambda: utf8_file)
    monkeypatch.setattr(window, "ask_encoding", lambda path: asked.append(path))
    window._quick_import()
    wait_for_import(qtbot, window)
    assert asked == []
    assert presenter.open_workspace_name == "Accounts"


def test_cancelling_the_picker_imports_nothing(
    qtbot: QtBot,
    window: MainWindow,  # noqa: F811 - the fixture imported above
    presenter: ShellPresenter,  # noqa: F811 - the fixture imported above
    windows_file: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(window, "ask_file", lambda: windows_file)
    monkeypatch.setattr(window, "ask_encoding", lambda _path: None)
    window._quick_import()
    wait_for_import(qtbot, window)
    assert presenter.open_workspace_id is None
    assert presenter.recents() == []
    assert window.current_page() == "home"
    assert window.statusBar().currentMessage() == "Import cancelled. Nothing was imported."


def test_a_wrong_pick_asks_again_with_the_reason(
    qtbot: QtBot,
    window: MainWindow,  # noqa: F811 - the fixture imported above
    presenter: ShellPresenter,  # noqa: F811 - the fixture imported above
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Eleven bytes in cp1252: not UTF-8, and an odd length that UTF-16 can't read.
    path = tmp_path / "Menu.csv"
    path.write_bytes("Name\nCafés\n".encode("cp1252"))
    picks = iter([Encoding.UTF16, Encoding.CP1252])
    asked: list[str] = []

    def pick(_path: Path) -> Encoding:
        asked.append(window.statusBar().currentMessage())
        return next(picks)

    monkeypatch.setattr(window, "ask_file", lambda: path)
    monkeypatch.setattr(window, "ask_encoding", pick)
    window._quick_import()
    wait_for_import(qtbot, window)
    assert len(asked) == 2
    assert "utf-16" in asked[1]
    assert presenter.open_workspace_name == "Menu"
