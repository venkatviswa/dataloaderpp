"""The Settings page as cards across the page (INT-077, Venkat's Dec 15 hand check).

The title row carries the page mark, Settings and one line on where settings are kept.
Under it the cards sit in two columns, and in one when the page is narrow:

- Appearance: the skin, the text size, which takes effect at the next start, and grid rows,
  comfortable or compact, which every grid takes at once (INT-075).
- Workspaces: remember recents, the two clear buttons, and what new workspaces keep.
- Loading: whether finished Bulk jobs are deleted at Salesforce (board 44), Keep watching
  Bulk jobs when I reopen the app (INT-132, off by default), then the rules the loader
  works by, read-only.
- Privacy and storage (board 44): the data folder's disk encryption with Check again, the
  client's strict workspaces, where their keys are kept, and what is not encrypted yet.
- Command line: the output format ``dlpp`` uses when a command does not say.
- This install: the version, the data folder and the preferences file, each folder with
  Show folder.

Each editable setting says where its value came from (STO-04). A value set by a ``DLPP_*``
variable greys its control and names the variable. Reset preferences sits at the foot.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from typing import Final, Protocol

from PySide6.QtCore import Qt
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.preferences import GridDensity, OutputFormat, SettingSource
from dataloaderpp.core.workspace import StrictStorage, VolumeStatus
from dataloaderpp.ui import components
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.settings_view import (
    DELETE_JOB_DATA,
    DELETE_JOB_DATA_NOTE,
    DENSITY_NOTE,
    TEXT_SIZE_NOTE,
    Fact,
    InstallInfo,
    density_choices,
    density_label,
    disk_fact,
    install_facts,
    loading_facts,
    output_choices,
    output_label,
    privacy_facts,
    source_text,
    text_size_choices,
    text_size_label,
    workspace_facts,
)
from dataloaderpp.ui.skins import SPACING

#: Below this page width the cards stack in one column.
TWO_COLUMNS_FROM: Final = 760
WHAT_LINE: Final = (
    "Saved in preferences.toml on this computer. A DLPP_ variable wins for its session."
)
RESET_NOTE: Final = (
    "Resets the skin, text size, grid rows, output format and window layout. "
    "Workspaces, recents and connections are not touched."
)
_TEXT_SIZE: Final = "appearance.font_scale"
_DENSITY: Final = "grid.density"
_OUTPUT: Final = "cli.output"
_PAST: Final = "advisor.past_failures"
_DELETE: Final = "jobs.delete_job_data"
#: INT-131 (board 32): the opt-in past-failure warnings.
PAST_FAILURES: Final = "Warn me about past failures when I plan a load"
PAST_FAILURES_NOTE: Final = (
    "Off by default. When on, each finished job keeps a summary for its object and "
    "operation: error codes, field names and counts. No record values and no row numbers."
)
PAST_FAILURES_OFF: Final = (
    "Turning it off stops new summaries and hides the warnings; the kept ones stay until "
    "you clear them."
)
CLEAR_SUMMARIES: Final = "Clear kept failure summaries"
_KEEP: Final = "loading.keep_watching"
#: INT-132 (board 35): watching Bulk jobs left running when the app closed.
KEEP_WATCHING: Final = "Keep watching Bulk jobs when I reopen the app"
KEEP_WATCHING_NOTE: Final = (
    "Off by default. When on, the Load page starts watching each job left running, if its "
    "sign-in still works without a browser. If a browser sign-in is needed, the job waits "
    "for your press."
)


class SummariesPort(Protocol):
    """The kept failure summaries (``FailureSummaries``), for every workspace of a client."""

    def kept(self, active_client: str | None) -> int: ...
    def clear(self, active_client: str | None) -> int: ...


class PrivacyPort(Protocol):
    """Board 44: the data folder's disk and the active client's strict workspaces
    (``WorkspaceService.storage``). ``again`` asks the operating system afresh."""

    def storage(self, active_client: str | None, *, again: bool = False) -> StrictStorage: ...


def kept_text(count: int) -> str:
    if count == 0:
        return "None kept"
    jobs = "job" if count == 1 else "jobs"
    return f"{count:,} kept, from {count:,} {jobs}"


_MARK: Final = 32


def _mark(name: str, icon: str, accessible: str, size: int) -> QLabel:
    mark = components.named(QLabel(), name, accessible)
    mark.setProperty("pageMark", True)
    components.set_icon(mark, icon)
    mark.setFixedSize(size, size)
    mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return mark


def _natural(widget: QWidget) -> QHBoxLayout:
    """A row that keeps ``widget`` at its natural width instead of stretching it."""
    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    row.addWidget(widget)
    row.addStretch(1)
    return row


class _Card:
    """A card with an icon, a title and a supporting line, then a grid of rows."""

    def __init__(self, name: str, icon: str, title: str, supporting: str) -> None:
        self.frame = components.card(name, title)
        column = QVBoxLayout(self.frame)
        column.setContentsMargins(SPACING["l"], SPACING["l"], SPACING["l"], SPACING["l"])
        column.setSpacing(SPACING["m"])
        head = QHBoxLayout()
        head.setSpacing(SPACING["m"])
        head.addWidget(_mark(f"{name}Mark", icon, title, _MARK), 0, Qt.AlignmentFlag.AlignTop)
        names = QVBoxLayout()
        names.setSpacing(2)
        names.addWidget(components.label(title, f"{name}Title", "section"))
        line = components.label(supporting, f"{name}Line", "supporting")
        line.setWordWrap(True)
        names.addWidget(line)
        head.addLayout(names, 1)
        column.addLayout(head)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(SPACING["l"])
        self.grid.setVerticalSpacing(SPACING["s"])
        self.grid.setColumnStretch(1, 1)
        column.addLayout(self.grid)
        # Cards side by side share a row's height; their rows stay at the top.
        column.addStretch(1)
        self._row = 0

    def control(self, text: str, widget: QWidget, source: QLabel | None = None) -> None:
        self.grid.addWidget(
            components.label(text, f"{widget.objectName()}Label", "muted"), self._row, 0
        )
        self.grid.addWidget(widget, self._row, 1, Qt.AlignmentFlag.AlignLeft)
        self._row += 1
        if source is not None:
            self.under(source)

    def under(self, widget: QWidget) -> None:
        """A muted line under the last row's control."""
        self.grid.addWidget(widget, self._row, 1)
        self._row += 1

    def fact(self, fact: Fact, name: str, action: QPushButton | None = None) -> QLabel:
        self.grid.addWidget(
            components.label(fact.label, f"{name}Label", "muted"),
            self._row,
            0,
            Qt.AlignmentFlag.AlignTop,
        )
        value = components.label(fact.value, name, "value")
        value.setWordWrap(True)
        value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        if action is None:
            self.grid.addWidget(value, self._row, 1)
        else:
            row = QHBoxLayout()
            row.setSpacing(SPACING["m"])
            row.addWidget(value, 1)
            row.addWidget(action, 0, Qt.AlignmentFlag.AlignTop)
            self.grid.addLayout(row, self._row, 1)
        self._row += 1
        if fact.note:
            note = components.label(fact.note, f"{name}Note", "small")
            note.setWordWrap(True)
            self.under(note)
        return value

    def widget(self, item: QWidget) -> None:
        self.grid.addWidget(item, self._row, 0, 1, 2)
        self._row += 1

    def layout(self, item: QHBoxLayout) -> None:
        self.grid.addLayout(item, self._row, 0, 1, 2)
        self._row += 1


class SettingsPage(QWidget):
    """The Settings page. The shell owns the skin picker and the recents handlers; this
    page owns the text size and the output format, saved through the shell presenter."""

    def __init__(
        self,
        presenter: ShellPresenter,
        skin: QComboBox,
        install: InstallInfo | None,
        open_folder: Callable[[Path], None],
        summaries: SummariesPort | None = None,
        privacy: PrivacyPort | None = None,
        platform: str = sys.platform,
    ) -> None:
        super().__init__()
        self.setObjectName("settingsPage")
        self._presenter = presenter
        self._summaries = summaries
        self._privacy = privacy
        self._platform = platform
        self._install = install
        self._open_folder = open_folder
        self._syncing = False
        self._two_columns: bool | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = components.named(QScrollArea(), "settingsScroll", "Settings")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        inner = components.named(QWidget(), "settingsBody")
        column = QVBoxLayout(inner)
        margin = SPACING["l"]
        column.setContentsMargins(margin, margin, margin, margin)
        column.setSpacing(SPACING["l"])
        column.addLayout(self._title_row())

        self.skin = skin
        self.skin_note = components.label("", "skinNote", "small")
        self.skin_note.setWordWrap(True)
        self.text_size = components.named(QComboBox(), "settingsTextSize", "Text size")
        self.text_size_source = components.label("", "settingsTextSizeSource", "small")
        self.grid_rows = components.named(QComboBox(), "settingsGridRows", "Grid rows")
        self.grid_rows_source = components.label("", "settingsGridRowsSource", "small")
        self.output = components.named(QComboBox(), "settingsOutput", "Output format")
        self.output_source = components.label("", "settingsOutputSource", "small")
        self.remember = components.named(QCheckBox("Remember recent workspaces"), "rememberRecents")
        self.clear_here = components.button("Clear recents for this client", "clearRecentsHere")
        self.clear_all = components.button("Clear recents for all clients", "clearRecentsAll")
        self.reset = components.button("Reset preferences…", "resetPreferences")
        self.past_failures = components.named(QCheckBox(PAST_FAILURES), "settingsPastFailures")
        self.past_failures_source = components.label("", "settingsPastFailuresSource", "small")
        self.clear_summaries = components.button(CLEAR_SUMMARIES, "settingsClearSummaries")
        self.kept = components.label("", "settingsKeptSummaries", "small")
        self.delete_job_data = components.named(QCheckBox(DELETE_JOB_DATA), "settingsDeleteJobData")
        self.delete_job_data_source = components.label("", "settingsDeleteJobDataSource", "small")
        self.check_again = components.button("Check again", "settingsCheckDisk")
        self._privacy_values: list[QLabel] = []
        self.keep_watching = components.named(QCheckBox(KEEP_WATCHING), "settingsKeepWatching")
        self.keep_watching_source = components.label("", "settingsKeepWatchingSource", "small")

        self._cards = (
            self._appearance(),
            self._workspaces(),
            self._loading(),
            self._command_line(),
            self._this_install(),
            self._advisor(),
            self._privacy_card(),
        )
        self._grid = QGridLayout()
        self._grid.setHorizontalSpacing(SPACING["l"])
        self._grid.setVerticalSpacing(SPACING["l"])
        column.addLayout(self._grid)
        column.addLayout(self._footer())
        column.addStretch(1)
        scroll.setWidget(inner)
        outer.addWidget(scroll)

        for density in density_choices():
            self.grid_rows.addItem(density_label(density), density.value)
        self.output.addItems([output_label(choice) for choice in output_choices()])
        for index, choice in enumerate(output_choices()):
            self.output.setItemData(index, choice.value)
        self.text_size.currentIndexChanged.connect(self._text_size_picked)
        self.grid_rows.currentIndexChanged.connect(self._grid_rows_picked)
        self.output.currentIndexChanged.connect(self._output_picked)
        self.past_failures.toggled.connect(self._past_failures_toggled)
        self.keep_watching.toggled.connect(self._keep_watching_toggled)
        self.clear_summaries.clicked.connect(self._clear_summaries)
        self.delete_job_data.toggled.connect(self._delete_job_data_toggled)
        self.check_again.clicked.connect(lambda: self.show_privacy(again=True))
        self._arrange(two_columns=True)
        self.sync()

    # Building

    def _title_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(SPACING["m"])
        row.addWidget(
            _mark("settingsMark", "settings", "Settings", 40), 0, Qt.AlignmentFlag.AlignTop
        )
        names = QVBoxLayout()
        names.setSpacing(2)
        names.addWidget(components.label("Settings", "settingsTitle", "pageTitle"))
        names.addWidget(components.label(WHAT_LINE, "settingsWhat", "muted"))
        row.addLayout(names, 1)
        return row

    def _appearance(self) -> QFrame:
        card = _Card(
            "settingsAppearanceCard", "type", "Appearance", "How the window looks on this computer"
        )
        card.control("Skin", self.skin)
        card.under(self.skin_note)
        card.control("Text size", self.text_size, self.text_size_source)
        note = components.label(TEXT_SIZE_NOTE, "settingsTextSizeNote", "small")
        card.under(note)
        card.control("Grid rows", self.grid_rows, self.grid_rows_source)
        card.under(components.label(DENSITY_NOTE, "settingsGridRowsNote", "small"))
        return card.frame

    def _workspaces(self) -> QFrame:
        card = _Card(
            "settingsWorkspacesCard",
            "layers",
            "Workspaces",
            "What Home remembers and what new workspaces keep",
        )
        card.widget(self.remember)
        buttons = QHBoxLayout()
        buttons.setSpacing(SPACING["s"])
        buttons.addWidget(self.clear_here)
        buttons.addWidget(self.clear_all)
        buttons.addStretch(1)
        card.layout(buttons)
        for index, fact in enumerate(workspace_facts()):
            card.fact(fact, f"settingsWorkspaceFact{index}")
        return card.frame

    def _loading(self) -> QFrame:
        card = _Card(
            "settingsLoadingCard",
            "upload",
            "Loading",
            "The rules every load follows",
        )
        card.widget(self.delete_job_data)
        card.under(self.delete_job_data_source)
        note = components.label(DELETE_JOB_DATA_NOTE, "settingsDeleteJobDataNote", "small")
        note.setWordWrap(True)
        card.under(note)
        card.widget(self.keep_watching)
        card.under(self.keep_watching_source)
        note = components.label(KEEP_WATCHING_NOTE, "settingsKeepWatchingNote", "small")
        note.setWordWrap(True)
        card.under(note)
        for index, fact in enumerate(loading_facts()):
            card.fact(fact, f"settingsLoadingFact{index}")
        return card.frame

    def _command_line(self) -> QFrame:
        card = _Card(
            "settingsCommandLineCard",
            "file-text",
            "Command line",
            "What dlpp prints when a command does not say",
        )
        card.control("Output format", self.output, self.output_source)
        return card.frame

    def _advisor(self) -> QFrame:
        """INT-131 (board 32): the opt-in past-failure warnings and their kept summaries."""
        card = _Card(
            "settingsAdvisorCard",
            "lightbulb",
            "Load Advisor",
            "What the Advisor keeps between jobs",
        )
        card.widget(self.past_failures)
        card.under(self.past_failures_source)
        note = components.label(PAST_FAILURES_NOTE, "settingsPastFailuresNote", "small")
        note.setWordWrap(True)
        card.under(note)
        row = QHBoxLayout()
        row.setSpacing(SPACING["s"])
        row.addWidget(self.clear_summaries)
        row.addWidget(self.kept, 1)
        card.layout(row)
        off = components.label(PAST_FAILURES_OFF, "settingsPastFailuresOff", "small")
        off.setWordWrap(True)
        card.under(off)
        return card.frame

    def _privacy_card(self) -> QFrame:
        """Board 44: what strict privacy needs from this computer. The values are filled
        by ``show_privacy``, as the page opens and on Check again."""
        card = _Card(
            "settingsPrivacyCard",
            "shield",
            "Privacy and storage",
            "What strict privacy needs from this computer",
        )
        empty = StrictStorage(VolumeStatus.UNKNOWN, 0, 0)
        facts = (disk_fact(empty.volume, self._platform), *privacy_facts(empty, self._platform))
        for index, fact in enumerate(facts):
            action = self.check_again if index == 0 else None
            self._privacy_values.append(card.fact(fact, f"settingsPrivacyFact{index}", action))
        return card.frame

    def _this_install(self) -> QFrame:
        card = _Card(
            "settingsInstallCard", "server", "This install", "Where DataLoader++ keeps its files"
        )
        version, data, prefs = install_facts(self._install)
        card.fact(version, "settingsVersion")
        info = self._install
        data_folder = info.data_folder if info else None
        prefs_folder = info.preferences_file.parent if info and info.preferences_file else None
        card.fact(data, "settingsDataFolder", self._show("settingsShowDataFolder", data_folder))
        card.fact(
            prefs, "settingsPreferencesFile", self._show("settingsShowPreferences", prefs_folder)
        )
        return card.frame

    def _show(self, name: str, folder: Path | None) -> QPushButton:
        button = components.button("Show folder", name, icon="folder-open")
        button.setEnabled(folder is not None)
        if folder is not None:
            button.clicked.connect(lambda _checked=False, f=folder: self._open_folder(f))
        return button

    def _footer(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(SPACING["m"])
        row.addWidget(self.reset)
        note = components.label(RESET_NOTE, "resetNote", "small")
        note.setWordWrap(True)
        row.addWidget(note, 1)
        return row

    # Layout

    def _arrange(self, *, two_columns: bool) -> None:
        if two_columns == self._two_columns:
            return
        self._two_columns = two_columns
        for card in self._cards:
            self._grid.removeWidget(card)
        appearance, workspaces, loading, command_line, install, advisor, privacy = self._cards
        places: tuple[tuple[QFrame, int, int], ...]
        if two_columns:
            places = (
                (appearance, 0, 0),
                (loading, 0, 1),
                (privacy, 1, 0),
                (install, 1, 1),
                (workspaces, 2, 0),
                (advisor, 2, 1),
                (command_line, 3, 0),
            )
        else:
            order = (appearance, workspaces, loading, privacy, command_line, advisor, install)
            places = tuple((card, row, 0) for row, card in enumerate(order))
        for card, row, col in places:
            self._grid.addWidget(card, row, col)
        self._grid.setColumnStretch(0, 1)
        self._grid.setColumnStretch(1, 1 if two_columns else 0)

    def resizeEvent(self, event: QResizeEvent) -> None:
        self._arrange(two_columns=event.size().width() >= TWO_COLUMNS_FROM)
        super().resizeEvent(event)

    # Values

    def sync(self) -> None:
        """Show the saved values and where they came from, as after a reset. The grid
        density is applied here too, so the window opens, and resets, at the saved one."""
        self._syncing = True
        try:
            size = self._presenter.setting(_TEXT_SIZE)
            self.text_size.clear()
            for scale in text_size_choices(float(size.value)):
                self.text_size.addItem(text_size_label(scale), scale)
            self.text_size.setCurrentIndex(self.text_size.findData(float(size.value)))
            self.text_size.setEnabled(size.source is not SettingSource.ENVIRONMENT)
            self.text_size_source.setText(source_text(_TEXT_SIZE, size))
            density = self._presenter.setting(_DENSITY)
            self.grid_rows.setCurrentIndex(self.grid_rows.findData(GridDensity(density.value)))
            self.grid_rows.setEnabled(density.source is not SettingSource.ENVIRONMENT)
            self.grid_rows_source.setText(source_text(_DENSITY, density))
            components.apply_density(GridDensity(density.value))
            output = self._presenter.setting(_OUTPUT)
            self.output.setCurrentIndex(self.output.findData(OutputFormat(output.value).value))
            self.output.setEnabled(output.source is not SettingSource.ENVIRONMENT)
            self.output_source.setText(source_text(_OUTPUT, output))
            past = self._presenter.setting(_PAST)
            self.past_failures.setChecked(bool(past.value))
            self.past_failures.setEnabled(past.source is not SettingSource.ENVIRONMENT)
            self.past_failures_source.setText(source_text(_PAST, past))
            delete = self._presenter.setting(_DELETE)
            self.delete_job_data.setChecked(bool(delete.value))
            self.delete_job_data.setEnabled(delete.source is not SettingSource.ENVIRONMENT)
            self.delete_job_data_source.setText(source_text(_DELETE, delete))
            keep = self._presenter.setting(_KEEP)
            self.keep_watching.setChecked(bool(keep.value))
            self.keep_watching.setEnabled(keep.source is not SettingSource.ENVIRONMENT)
            self.keep_watching_source.setText(source_text(_KEEP, keep))
            self.show_kept()
            self.show_privacy()
        finally:
            self._syncing = False

    def show_kept(self) -> None:
        """The kept failure summaries for the current client, and whether Clear is on."""
        count = 0
        if self._summaries is not None:
            try:
                count = self._summaries.kept(self._presenter.active_client)
            except DataLoaderError, OSError:
                count = 0
        self.kept.setText(kept_text(count))
        self.clear_summaries.setEnabled(count > 0)

    def show_privacy(self, *, again: bool = False) -> None:
        """Board 44: the disk line and the strict workspaces for the current client."""
        storage = StrictStorage(VolumeStatus.UNKNOWN, 0, 0)
        if self._privacy is not None:
            try:
                storage = self._privacy.storage(self._presenter.active_client, again=again)
            except DataLoaderError, OSError:
                storage = StrictStorage(VolumeStatus.UNKNOWN, 0, 0)
        disk = disk_fact(storage.volume, self._platform)
        facts = (disk, *privacy_facts(storage, self._platform))
        for index, (label, fact) in enumerate(zip(self._privacy_values, facts, strict=True)):
            label.setText(fact.value)
            note = self.findChild(QLabel, f"settingsPrivacyFact{index}Note")
            if note is not None:
                note.setText(fact.note)

    def _delete_job_data_toggled(self, checked: bool) -> None:
        if self._syncing:
            return
        resolved = self._presenter.set_setting(_DELETE, checked)
        self.delete_job_data_source.setText(source_text(_DELETE, resolved))

    def _past_failures_toggled(self, checked: bool) -> None:
        if self._syncing:
            return
        resolved = self._presenter.set_setting(_PAST, checked)
        self.past_failures_source.setText(source_text(_PAST, resolved))

    def _keep_watching_toggled(self, checked: bool) -> None:
        if self._syncing:
            return
        resolved = self._presenter.set_setting(_KEEP, checked)
        self.keep_watching_source.setText(source_text(_KEEP, resolved))

    def _clear_summaries(self) -> None:
        if self._summaries is not None:
            self._summaries.clear(self._presenter.active_client)
        self.show_kept()

    def _text_size_picked(self, index: int) -> None:
        if self._syncing or index < 0:
            return
        resolved = self._presenter.set_setting(_TEXT_SIZE, float(self.text_size.itemData(index)))
        self.text_size_source.setText(source_text(_TEXT_SIZE, resolved))

    def _grid_rows_picked(self, index: int) -> None:
        if self._syncing or index < 0:
            return
        resolved = self._presenter.set_setting(
            _DENSITY, GridDensity(self.grid_rows.itemData(index))
        )
        self.grid_rows_source.setText(source_text(_DENSITY, resolved))
        components.apply_density(GridDensity(resolved.value))

    def _output_picked(self, index: int) -> None:
        if self._syncing or index < 0:
            return
        value = OutputFormat(self.output.itemData(index))
        resolved = self._presenter.set_setting(_OUTPUT, value)
        self.output_source.setText(source_text(_OUTPUT, resolved))
