"""The Environment Manager page (INT-058), laid out as the Dec 15 concept
(reviews/2026-12-15-visual-redesign/02-Environment-Manager).

The page holds what the left dock and the Context pane held before: the filter and tree on
the left (`EnvironmentDock`) and the selected node's details on the right
(`EnvironmentDetails`), under a page title with Add environment. It decides nothing itself;
the dock and the presenter behind it do (GUI-01).
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.ui import components
from dataloaderpp.ui.design.tokens import SPACE
from dataloaderpp.ui.environment_dock import EnvironmentDetails, EnvironmentDock

#: The tree column's width, as the concept draws it beside the details.
TREE_WIDTH: Final = 340


class EnvironmentsPage(QWidget):
    """The title row, then the tree beside the details."""

    def __init__(
        self, dock: EnvironmentDock, details: EnvironmentDetails, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("page_environments")
        self._dock = dock
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self._title_row())
        line = QFrame()
        line.setObjectName("environmentsRule")
        line.setProperty("separator", True)
        line.setFrameShape(QFrame.Shape.HLine)
        column.addWidget(line)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        holder = QFrame()
        holder.setObjectName("environmentsTree")
        holder.setProperty("treeColumn", True)
        holder.setFixedWidth(TREE_WIDTH)
        tree = QVBoxLayout(holder)
        tree.setContentsMargins(SPACE.section, SPACE.section, SPACE.section, SPACE.section)
        tree.addWidget(dock)
        body.addWidget(holder)
        divider = QFrame()
        divider.setObjectName("environmentsDivider")
        divider.setFrameShape(QFrame.Shape.VLine)
        divider.setProperty("separator", True)
        divider.setFixedWidth(1)
        body.addWidget(divider)
        scroll = QScrollArea()
        scroll.setObjectName("nodeDetailsScroll")
        scroll.setWidget(details)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body.addWidget(scroll, 1)
        column.addLayout(body, 1)

    def _title_row(self) -> QWidget:
        row_widget = QWidget()
        row_widget.setObjectName("environmentsTitleRow")
        row = QHBoxLayout(row_widget)
        row.setContentsMargins(SPACE.page, SPACE.section, SPACE.page, SPACE.section)
        row.setSpacing(SPACE.section - 4)
        mark = components.label("", "environmentsMark")
        mark.setAccessibleName("Environment Manager")
        mark.setProperty("pageMark", True)
        mark.setProperty(components.ICON_PROPERTY, "layers")
        mark.setFixedSize(40, 40)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(mark)
        title: QLabel = components.label("Environment Manager", "environmentsTitle", "pageTitle")
        row.addWidget(title)
        row.addStretch(1)
        self._add = components.button(
            "Add environment", "addEnvironmentButton", primary=True, icon="plus"
        )
        self._add.setToolTip(
            "Adds an environment to the selected org family. With none selected, it offers "
            "what you can add here."
        )
        self._add.clicked.connect(self._add_clicked)
        row.addWidget(self._add)
        return row_widget

    def _add_clicked(self) -> None:
        if not self._dock.add_environment_here():
            self.show_menu(self._dock.add_menu())

    def show_menu(self, menu: QMenu) -> None:
        """Open the Add menu under the button (a seam for tests)."""
        menu.popup(self._add.mapToGlobal(QPoint(0, self._add.height())))
