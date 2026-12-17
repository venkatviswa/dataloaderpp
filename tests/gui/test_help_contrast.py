"""INT-102: the Help windows stay readable in every skin. Venkat's Dec 17 hand test, Glass
on macOS: the user guide's page was black and its text showed only when selected, because
the page took the desktop's dark-mode base color under the skin's dark text. Here the
desktop is put in dark mode, each Help window is drawn in each skin, and the text on its
page is measured against the page."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator

import pytest
from PySide6.QtGui import QColor, QImage, QPalette
from PySide6.QtWidgets import QApplication, QMainWindow, QTextBrowser, QWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.ui import theme
from dataloaderpp.ui.help_dialogs import AboutDialog, UserGuide
from dataloaderpp.ui.help_view import AboutFact
from dataloaderpp.ui.skins import SKINS, Skin, SkinId, contrast_ratio


@pytest.fixture
def dark_desktop(qapp: QApplication) -> Iterator[None]:
    """The desktop's dark mode, as macOS gives it: a black base and white text."""
    before = qapp.palette()
    dark = QPalette(before)
    for role, color in (
        (QPalette.ColorRole.Window, "#1e1e1e"),
        (QPalette.ColorRole.Base, "#000000"),
        (QPalette.ColorRole.Text, "#ffffff"),
        (QPalette.ColorRole.WindowText, "#ffffff"),
    ):
        dark.setColor(role, QColor(color))
    qapp.setPalette(dark)
    yield
    qapp.setPalette(before)


def _hex(image: QImage, x: int, y: int) -> str:
    return QColor(image.pixel(x, y)).name()


def _page_and_text(view: QTextBrowser) -> tuple[str, str]:
    """The page's color (the commonest pixel) and the text's (the pixel farthest from it)."""
    image = view.viewport().grab().toImage()
    counts = Counter(
        _hex(image, x, y) for x in range(0, image.width(), 2) for y in range(0, image.height(), 2)
    )
    page = counts.most_common(1)[0][0]
    text = max(counts, key=lambda color: contrast_ratio(color, page))
    return page, text


def _window(qtbot: QtBot, skin: Skin) -> QMainWindow:
    """A window skinned as `MainWindow.apply_skin` skins it."""
    window = QMainWindow()
    qtbot.addWidget(window)
    theme.apply_to(window, skin)
    theme.apply_app_palette(skin)
    return window


def _shown(qtbot: QtBot, dialog: QWidget) -> None:
    """Show a dialog its window owns (the window closes it at teardown)."""
    dialog.show()
    qtbot.waitExposed(dialog)


@pytest.mark.usefixtures("dark_desktop")
@pytest.mark.parametrize("skin_id", list(SkinId))
def test_the_user_guide_reads_in_every_skin(qtbot: QtBot, skin_id: SkinId) -> None:
    skin = SKINS[skin_id]
    window = _window(qtbot, skin)
    guide = UserGuide(window)
    _shown(qtbot, guide)
    view = guide.findChild(QTextBrowser, "guideText")
    assert view is not None
    page, text = _page_and_text(view)
    needed = 7.0 if skin_id is SkinId.HIGH_CONTRAST else 4.5
    assert contrast_ratio(page, text) >= needed, (skin_id, page, text)
    assert contrast_ratio(page, skin.tokens.text) >= needed, (skin_id, page)
    link = view.palette().color(QPalette.ColorRole.Link).name()
    assert contrast_ratio(page, link) >= 4.5, (skin_id, page, link)


@pytest.mark.usefixtures("dark_desktop")
@pytest.mark.parametrize("skin_id", list(SkinId))
def test_the_notices_in_about_read_in_every_skin(qtbot: QtBot, skin_id: SkinId) -> None:
    skin = SKINS[skin_id]
    window = _window(qtbot, skin)
    about = AboutDialog((AboutFact("Version", "0.0.0"),), window)
    _shown(qtbot, about)
    view = about.findChild(QTextBrowser, "aboutNotices")
    assert view is not None
    page, _text = _page_and_text(view)
    needed = 7.0 if skin_id is SkinId.HIGH_CONTRAST else 4.5
    assert contrast_ratio(page, skin.tokens.text) >= needed, (skin_id, page)
