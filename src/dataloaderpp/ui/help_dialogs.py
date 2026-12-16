"""The windows the Help menu opens (INT-084): the keyboard shortcut sheet, the user guide
and About. None of them makes a network call; a web link opens in the browser only when
clicked."""

from __future__ import annotations

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.ui import components
from dataloaderpp.ui.branding import ABOUT_PX, brand_pixmap
from dataloaderpp.ui.help_view import (
    GUIDE_NOTE,
    GUIDE_PAGES,
    KEY_SHEET,
    MAC_NOTE,
    AboutFact,
    guide_page,
    guide_text,
    notices,
)
from dataloaderpp.ui.skins import SPACING


def _named[W: QWidget](widget: W, name: str) -> W:
    widget.setObjectName(name)
    return widget


def _close_row(dialog: QDialog) -> QDialogButtonBox:
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    buttons.rejected.connect(dialog.close)
    return buttons


class ShortcutSheet(QDialog):
    """Every key, by screen (F1 or Ctrl+/)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("shortcutSheet")
        self.setWindowTitle("Keyboard shortcuts")
        layout = QVBoxLayout(self)
        layout.setSpacing(SPACING["s"])
        note = _named(QLabel(MAC_NOTE), "shortcutNote")
        note.setWordWrap(True)
        layout.addWidget(note)
        table = _named(QTableWidget(len(KEY_SHEET), 3), "shortcutTable")
        table.setAccessibleName("Keyboard shortcuts")
        table.setHorizontalHeaderLabels(["Where", "Keys", "What"])
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        for row, line in enumerate(KEY_SHEET):
            keys = components.key_text(line.keys[0]) if line.keys else line.shown
            for column, text in enumerate((line.where, keys, line.what)):
                table.setItem(row, column, QTableWidgetItem(text))
        header = table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)
        layout.addWidget(table, 1)
        layout.addWidget(_close_row(self))
        self.resize(640, 620)


class UserGuide(QDialog):
    """The user guide, from the pages bundled with the app, so it opens offline."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("userGuide")
        self.setWindowTitle("DataLoader++ user guide")
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        self._pages = _named(QListWidget(), "guidePages")
        self._pages.setAccessibleName("Guide pages")
        self._pages.addItems([title for title, _name in GUIDE_PAGES])
        self._pages.setFixedWidth(190)
        self._text = _named(QTextBrowser(), "guideText")
        self._text.setAccessibleName("Guide page")
        # Links are followed here: guide pages open in place, web links in the browser.
        self._text.setOpenLinks(False)
        self._text.anchorClicked.connect(self._follow)
        row.addWidget(self._pages)
        row.addWidget(self._text, 1)
        layout.addLayout(row, 1)
        self._note = _named(QLabel(""), "guideNote")
        self._note.setWordWrap(True)
        layout.addWidget(self._note)
        layout.addWidget(_close_row(self))
        self._pages.currentRowChanged.connect(self._show)
        self._pages.setCurrentRow(0)
        self.resize(900, 680)

    def _show(self, row: int) -> None:
        if row < 0:
            return
        self._note.setText("")
        self._text.setMarkdown(guide_text(GUIDE_PAGES[row][1]))

    def _follow(self, url: QUrl) -> None:
        if url.scheme() in ("http", "https"):
            QDesktopServices.openUrl(url)
            return
        target = url.toString()
        if target.startswith("#"):
            self._text.scrollToAnchor(url.fragment())
            return
        page = guide_page(target)
        if page is None:
            self._note.setText(GUIDE_NOTE)
            return
        names = [name for _title, name in GUIDE_PAGES]
        self._pages.setCurrentRow(names.index(page))


class AboutDialog(QDialog):
    """The version, what it runs on, the license and the third-party notices."""

    def __init__(self, facts: tuple[AboutFact, ...], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("aboutDialog")
        self.setWindowTitle("About DataLoader++")
        layout = QVBoxLayout(self)
        layout.setSpacing(SPACING["s"])
        title = _named(QLabel("DataLoader++"), "aboutTitle")
        title.setProperty("role", "pageTitle")
        # INT-089: the app's icon beside its name, at 64 px.
        icon = _named(QLabel(), "aboutIcon")
        icon.setAccessibleName("DataLoader++ icon")
        icon.setPixmap(brand_pixmap(ABOUT_PX, self.devicePixelRatioF()))
        icon.setFixedSize(ABOUT_PX, ABOUT_PX)
        heading = QHBoxLayout()
        heading.setSpacing(SPACING["m"])
        heading.addWidget(icon)
        heading.addWidget(title, 1)
        layout.addLayout(heading)
        summary = QLabel("Local-first Salesforce data prep, privacy masking and loader.")
        summary.setWordWrap(True)
        layout.addWidget(summary)
        form = QFormLayout()
        for fact in facts:
            value = QLabel(fact.value)
            value.setObjectName(f"about{fact.label.replace(' ', '')}")
            form.addRow(QLabel(fact.label), value)
        layout.addLayout(form)
        layout.addWidget(QLabel("Third-party notices"))
        body = _named(QTextBrowser(), "aboutNotices")
        body.setAccessibleName("Third-party notices")
        body.setOpenLinks(False)
        body.setPlainText(notices())
        layout.addWidget(body, 1)
        layout.addWidget(_close_row(self))
        self.resize(620, 560)
