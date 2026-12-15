"""INT-056: the redesigned Data Explorer and the design system under it.

The grid header paints each column's type icon and quality bar from the model; the
selected column is underlined and tinted; the inspector shows the column's figures and its
formats as bars; the theme repaints all of it per skin; the page gives the grid the window
and puts the docks back on leaving; Inter is bundled and becomes the window font.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import (
    QApplication,
    QDockWidget,
    QFrame,
    QLabel,
    QListWidget,
    QPushButton,
    QTableView,
    QToolButton,
    QWidget,
)
from pytestqt.qtbot import QtBot

from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.preferences import Theme
from dataloaderpp.ui import theme as theme_module
from dataloaderpp.ui.data_page import DataPage
from dataloaderpp.ui.data_view import ColumnKind, ColumnMeta, DataPresenter
from dataloaderpp.ui.design import typography
from dataloaderpp.ui.design.tokens import SIZE
from dataloaderpp.ui.grid.bars import (
    LABEL_ROLE,
    PERCENT_ROLE,
    SHARE_ROLE,
    BarListDelegate,
    MetricBar,
)
from dataloaderpp.ui.grid.colors import GridColors
from dataloaderpp.ui.grid.delegates import GridDelegate
from dataloaderpp.ui.grid.header import GridHeader
from dataloaderpp.ui.grid.model import META_ROLE, MISSING_ROLE, GridTableModel
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from dataloaderpp.ui.skins import SKINS, SkinId
from tests.gui.harness.services import FakeServices

CSV = (
    b"Legacy_Id,Name,Phone,Revenue,Fax\n"
    + b"".join(
        f"NW-{n:02d},Synthetic {chr(65 + n % 4)},(555) 201-{4400 + n % 3},{(n % 4) * 1000 + 500},\n".encode()
        for n in range(1, 11)
    )
    + b'NW-11,"",555.201.7781,2500,\n'
)


@pytest.fixture
def opened(fake_services: FakeServices, tmp_path: Path) -> tuple[str, str]:
    client = fake_services.registry.create_client("Acme Synthetic")
    workspace = fake_services.workspaces.create(client.id, "Q4").workspace
    source = tmp_path / "accounts.csv"
    source.write_bytes(CSV)
    fake_services.imports.import_csv(workspace.id, source, CsvOptions(), active_client=client.id)
    return workspace.id, client.id


@pytest.fixture
def page(qtbot: QtBot, fake_services: FakeServices, opened: tuple[str, str]) -> DataPage:
    presenter = DataPresenter(fake_services.previews, fake_services.profiles)
    widget = DataPage(presenter)
    qtbot.addWidget(widget)
    widget.resize(1280, 800)
    widget.show()
    qtbot.waitExposed(widget)
    widget.show_workspace(*opened)
    find(widget, QPushButton, "profileNowButton").click()
    return widget


def find[T](widget: object, kind: type[T], name: str) -> T:
    child = widget.findChild(kind, name)  # type: ignore[attr-defined]
    assert child is not None, name
    return child


def test_the_title_shows_the_table_and_the_one_primary_action(page: DataPage) -> None:
    assert find(page, QLabel, "tableTitle").text() == "Imported table"
    assert find(page, QLabel, "tableMeta").text().startswith("11 rows · 5 columns · made ")
    primary = [b for b in page.findChildren(QPushButton) if b.property("primary")]
    assert [b.objectName() for b in primary] == ["openPrepareButton"]
    assert find(page, QLabel, "tableIcon").property("pageMark") is True


def test_the_grid_header_carries_each_columns_kind(page: DataPage) -> None:
    grid = find(page, QTableView, "dataGrid")
    header = grid.horizontalHeader()
    assert isinstance(header, GridHeader)
    model = grid.model()
    names = [model.headerData(c, Qt.Orientation.Horizontal) for c in range(model.columnCount())]
    assert names == ["Legacy_Id", "Name", "Phone", "Revenue", "Fax"]
    kinds = [
        model.headerData(c, Qt.Orientation.Horizontal, META_ROLE).kind
        for c in range(model.columnCount())
    ]
    assert kinds == [
        ColumnKind.ID,
        ColumnKind.TEXT,
        ColumnKind.TEXT,
        ColumnKind.NUMBER,
        ColumnKind.EMPTY,
    ]
    assert header.height() >= SIZE.grid_header
    # A header section is wide enough for its icon and its bold name.
    assert (
        header.sectionSizeFromContents(1).width()
        > header.fontMetrics().horizontalAdvance("Name") + SIZE.icon
    )


def test_numbers_sit_right_and_missing_values_are_marked(page: DataPage) -> None:
    model = find(page, QTableView, "dataGrid").model()
    revenue = model.index(0, 3)
    assert model.data(revenue, Qt.ItemDataRole.TextAlignmentRole) & Qt.AlignmentFlag.AlignRight
    name = model.index(0, 1)
    assert not model.data(name, Qt.ItemDataRole.TextAlignmentRole) & Qt.AlignmentFlag.AlignRight
    fax = model.index(0, 4)
    assert model.data(fax, MISSING_ROLE) is True
    assert model.data(name, MISSING_ROLE) in (None, False)


def test_selecting_a_cell_underlines_and_tints_its_column(qtbot: QtBot, page: DataPage) -> None:
    grid = find(page, QTableView, "dataGrid")
    header = grid.horizontalHeader()
    assert isinstance(header, GridHeader)
    grid.setCurrentIndex(grid.model().index(0, 2))
    assert header.selected() == 2
    delegate = grid.itemDelegate()
    assert isinstance(delegate, GridDelegate)
    assert delegate.column() == 2
    assert find(page, QLabel, "columnTitle").text() == "Phone"
    assert find(page, QLabel, "profile_Filled").text() == "11"
    assert find(page, QLabel, "profile_Null_or_blank").text() == "0"
    quality = find(page, MetricBar, "columnQuality")
    assert quality.isVisible()
    filled, flagged = quality.shares()
    assert filled == pytest.approx(10 / 11)
    assert flagged == pytest.approx(1 / 11)


def test_formats_show_as_bars_with_the_same_words(page: DataPage) -> None:
    grid = find(page, QTableView, "dataGrid")
    grid.setCurrentIndex(grid.model().index(0, 2))
    formats = find(page, QListWidget, "formatsList")
    assert isinstance(formats.itemDelegate(), BarListDelegate)
    first = formats.item(0)
    assert first.text() == "(999) 999-9999 · 10 (91%)"
    assert first.data(LABEL_ROLE) == "(999) 999-9999"
    assert first.data(PERCENT_ROLE) == "91%"
    assert first.data(SHARE_ROLE) == pytest.approx(10 / 11)
    # The list is sized to its rows, so the inspector scrolls as one column.
    assert formats.height() >= sum(formats.sizeHintForRow(i) for i in range(formats.count()))


def test_the_inspector_keeps_to_its_width_band(page: DataPage) -> None:
    inspector = find(page, QFrame, "profilePanel")
    assert inspector.property("inspector") is True
    assert SIZE.inspector_min <= inspector.width() <= SIZE.inspector_max


def test_re_import_lives_in_the_more_menu(page: DataPage) -> None:
    more = find(page, QToolButton, "moreButton")
    assert [a.objectName() for a in more.menu().actions()] == ["reimportAction"]


def test_sort_menu_sorts_by_the_selected_column(page: DataPage) -> None:
    grid = find(page, QTableView, "dataGrid")
    grid.setCurrentIndex(grid.model().index(0, 2))
    menu = find(page, QToolButton, "sortButton").menu()
    by_selected = next(a for a in menu.actions() if a.objectName() == "sortSelectedAction")
    by_selected.trigger()
    assert find(page, QLabel, "sortLabel").text() == "Sort: Phone ↑"
    clear = next(a for a in menu.actions() if a.objectName() == "clearSortAction")
    clear.trigger()
    assert find(page, QLabel, "sortLabel").text() == "Sort: none"


@pytest.mark.parametrize("skin_id", list(SkinId), ids=lambda s: s.value)
def test_the_theme_repaints_the_grid_in_each_skin(page: DataPage, skin_id: SkinId) -> None:
    skin = SKINS[skin_id]
    theme_module.apply_to(page, skin)
    expected = GridColors.for_skin(skin)
    grid = find(page, QTableView, "dataGrid")
    header = grid.horizontalHeader()
    assert isinstance(header, GridHeader)
    assert header.colors() == expected
    assert grid.itemDelegate().colors() == expected  # type: ignore[attr-defined]
    assert find(page, MetricBar, "columnQuality").colors() == expected
    assert find(page, QLabel, "tableIcon").pixmap().isNull() is False
    assert find(page, QLabel, "searchLens").pixmap().isNull() is False


def test_the_grid_model_holds_names_and_meta_apart(page: DataPage) -> None:
    model = find(page, QTableView, "dataGrid").model()
    assert isinstance(model, GridTableModel)
    meta = model.meta(3)
    assert isinstance(meta, ColumnMeta)
    assert meta.numeric is True
    assert model.headerData(3, Qt.Orientation.Horizontal) == "Revenue"
    assert model.headerData(3, Qt.Orientation.Horizontal, Qt.ItemDataRole.ToolTipRole) == (
        meta.tooltip
    )
    assert model.meta(99) is None


def test_the_data_explorer_gives_the_grid_the_window(
    qtbot: QtBot, fake_services: FakeServices, opened: tuple[str, str]
) -> None:
    workspace_id, client_id = opened
    shell = ShellPresenter(
        fake_services.registry,
        fake_services.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ={},
    )
    try:
        shell.select_client(client_id)
        shell.open_workspace(workspace_id)
        shell.set_theme(Theme.STANDARD)
        window = MainWindow(
            shell, data=DataPresenter(fake_services.previews, fake_services.profiles)
        )
        qtbot.addWidget(window)
        window.resize(1280, 800)
        window.show()
        qtbot.waitExposed(window)
        # INT-058: the Environment Manager is a page; the Context dock steps aside.
        env = find(window, QDockWidget, "contextPane")
        assert env.isVisible()
        window.go("data")
        qtbot.waitUntil(lambda: not env.isVisible())
        window.go("home")
        qtbot.waitUntil(env.isVisible)
    finally:
        shell.shutdown()


def test_inter_is_bundled_at_the_body_size(qtbot: QtBot) -> None:
    family = typography.load_fonts()
    assert family == typography.FAMILY == "Inter"
    assert "Inter" in QFontDatabase.families()
    styles = set(QFontDatabase.styles("Inter"))
    assert {"Regular", "Medium", "Bold"} <= styles
    font = typography.base_font(QFont("Sans Serif", 9), family)
    assert font.families()[0] == "Inter"
    assert font.pointSizeF() >= typography.BODY_POINTS


def test_the_data_explorer_alone_uses_inter_at_the_application_size(qtbot: QtBot) -> None:
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    before = QFont(app.font())
    try:
        # The application font carries the user's font scale; the page keeps that size.
        scaled = QFont(before)
        scaled.setPointSizeF(12.5)
        app.setFont(scaled)
        widget = QWidget()
        qtbot.addWidget(widget)
        assert typography.apply(widget) == "Inter"
        assert widget.font().families()[0] == "Inter"
        assert widget.font().pointSizeF() == pytest.approx(12.5)
    finally:
        app.setFont(before)
    # The rest of the window keeps the system font until each screen is redesigned.
    assert app.font().families()[0] != "Inter"
