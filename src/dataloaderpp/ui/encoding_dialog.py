"""The encoding picker (INT-085): shown when a CSV given to the app isn't UTF-8.

It offers the encodings `dlpp import --encoding` reads, opens on Windows (cp1252) and shows
the file's first lines as the picked encoding reads them, so the right one is easy to see.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.core.preferences import Encoding
from dataloaderpp.ui import components
from dataloaderpp.ui.encoding_view import CHOICES, FIRST_PICK, preview
from dataloaderpp.ui.skins import SPACING


class EncodingDialog(QDialog):
    def __init__(self, path: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("encodingPicker")
        self.setWindowTitle("Pick the file's encoding")
        self._path = path
        layout = QVBoxLayout(self)
        layout.setSpacing(SPACING["m"])
        note = QLabel(
            f"{path.name} isn't UTF-8. Pick the encoding it was saved in; the lines below "
            "show how it reads. Files saved as CSV by Excel on Windows are often Windows "
            "(cp1252)."
        )
        note.setObjectName("encodingNote")
        note.setWordWrap(True)
        layout.addWidget(note)
        form = QFormLayout()
        self._box = components.named(QComboBox(), "encodingBox", "Encoding")
        for choice in CHOICES:
            self._box.addItem(choice.label, choice.encoding)
        self._box.setCurrentIndex([c.encoding for c in CHOICES].index(FIRST_PICK))
        form.addRow("Encoding", self._box)
        layout.addLayout(form)
        self._preview = QPlainTextEdit()
        self._preview.setObjectName("encodingPreview")
        self._preview.setAccessibleName("The first lines of the file")
        self._preview.setReadOnly(True)
        self._preview.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self._preview.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self._preview.setMinimumSize(520, 140)
        layout.addWidget(self._preview)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.setObjectName("encodingButtons")
        ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok is not None:
            ok.setText("Import")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._box.currentIndexChanged.connect(lambda _i: self._redraw())
        self._redraw()

    def encoding(self) -> Encoding:
        return Encoding(self._box.currentData())

    def _redraw(self) -> None:
        try:
            text = preview(self._path, self.encoding())
        except OSError:
            text = "The file can't be read."
        self._preview.setPlainText(text)
