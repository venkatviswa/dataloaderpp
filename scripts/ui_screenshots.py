"""Render Home, Data and Prepare in each skin at 1,440 by 900 over synthetic data (INT-054).

For evidence and hand checks, not a gate: fonts differ per machine, so the pictures are
looked at, not compared. Run from the repository root:

    QT_QPA_PLATFORM=offscreen uv run python scripts/ui_screenshots.py --out shots

INT-056: ``--explorer`` renders only the redesigned Data Explorer, profiled, with the Phone
column selected, over 5,000 made-up accounts, at each of ``--sizes`` (1280x800, 1440x900
and 1920x1080 by default) in each skin, as ``data-<skin>-<width>x<height>.png``.

INT-057: ``--home`` renders only the redesigned Home over three made-up workspaces (one
imported and profiled, one imported, one empty), at each of ``--sizes`` in each skin, as
``home-<skin>-<width>x<height>.png``.

The data is made up (a Northwind-style accounts table) in a throwaway data folder; nothing
of the user's is read or written.
"""

from __future__ import annotations

import argparse
import random
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QCoreApplication, QItemSelectionModel, Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QTabBar,
    QTableView,
    QTableWidget,
    QTableWidgetItem,
    QTreeWidget,
)

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dataloaderpp.core.bindings import OrgIdentity  # noqa: E402
from dataloaderpp.core.bulk_ingest import IngestTarget, IngestUpload  # noqa: E402
from dataloaderpp.core.imports import CsvOptions  # noqa: E402
from dataloaderpp.core.preferences import Theme  # noqa: E402
from dataloaderpp.core.profiling import ProfileOptions  # noqa: E402
from dataloaderpp.core.registry import Environment  # noqa: E402
from dataloaderpp.ui.connect_view import Method  # noqa: E402
from dataloaderpp.ui.data_page import DataPage  # noqa: E402
from dataloaderpp.ui.data_view import DataPresenter  # noqa: E402
from dataloaderpp.ui.mapping_page import MappingPage  # noqa: E402
from dataloaderpp.ui.mapping_view import MappingPresenter, TargetSession  # noqa: E402
from dataloaderpp.ui.prepare_page import PreparePage  # noqa: E402
from dataloaderpp.ui.prepare_view import PreparePresenter  # noqa: E402
from dataloaderpp.ui.prepare_widgets import ColumnList  # noqa: E402
from dataloaderpp.ui.presenter import ShellPresenter  # noqa: E402
from dataloaderpp.ui.query_page import QueryPage  # noqa: E402
from dataloaderpp.ui.query_view import QueryPresenter  # noqa: E402
from dataloaderpp.ui.settings_view import InstallInfo  # noqa: E402
from dataloaderpp.ui.shell import MainWindow  # noqa: E402
from tests.gui.harness.services import open_fake_services  # noqa: E402
from tests.gui.harness.transport import FakeTransport  # noqa: E402

PAGES = ("home", "data", "prepare")
SKINS = ("standard", "dark", "high_contrast", "glass")
STATES = ("VA", "va", "Virginia", "MD", "Delware")
SIZE = (1440, 900)
#: The sizes the Data Explorer is shown at for acceptance (INT-056).
EXPLORER_SIZES = ((1280, 800), (1440, 900), (1920, 1080))
EXPLORER_ROWS = 5_000
_CITIES = (
    ("Richmond", "VA"),
    ("Baltimore", "MD"),
    ("Wilmington", "DE"),
    ("Raleigh", "NC"),
    ("Columbus", "OH"),
    ("Austin", "TX"),
    ("Denver", "CO"),
    ("Portland", "OR"),
)
_WORDS = ("Northwind", "Harbor", "Summit", "Bluebird", "Cedar", "Lumen", "Granite", "Maple")
_KINDS = ("Logistics", "Foods", "Health", "Labs", "Outfitters", "Capital", "Systems")
_OWNERS = ("avery.lee", "jordan.park", "sam.rivera", "casey.nguyen", "riley.shah")
_INDUSTRIES = ("Retail", "Healthcare", "Manufacturing", "Finance", "Education", "Energy")


def _csv() -> bytes:
    rows = [
        f"NW-{i},Account number {i} Holdings,{STATES[i % 5]},{i * 1000},"
        f"A long description for account {i} that runs past the column width"
        for i in range(1, 60)
    ]
    return ("Legacy_Id,Name,BillingState,AnnualRevenue,Description\n" + "\n".join(rows)).encode()


def accounts_csv(rows: int = EXPLORER_ROWS, seed: int = 56) -> bytes:
    """Made-up accounts for the Data Explorer pictures: fictional 555-01xx phone numbers,
    example.com addresses, a few blanks and a few phone numbers in another format, so the
    profile has something to show. The same seed gives the same file."""
    pick = random.Random(seed)  # noqa: S311 - made-up data, not security
    lines = [
        "Legacy ID,Account Name,Billing City,Billing State,Phone,Website,Industry,"
        "Annual Revenue,Employees,Customer Since,Active,Owner Email"
    ]
    for i in range(1, rows + 1):
        city, state = _CITIES[i % len(_CITIES)]
        name = f"{pick.choice(_WORDS)} {pick.choice(_KINDS)} {i}"
        area = pick.choice((202, 312, 415, 512, 614, 720, 804, 919))
        line = pick.randrange(100)
        roll = pick.random()
        if roll < 0.04:
            phone = ""
        elif roll < 0.10:
            phone = f"{area}.555.01{line:02d}"
        else:
            phone = f"({area}) 555-01{line:02d}"
        slug = name.split()[0].lower()
        website = "" if pick.random() < 0.12 else f"https://{slug}{i}.example.com"
        revenue = pick.randrange(50, 50_000) * 1_000
        employees = pick.randrange(5, 5_000)
        since = f"20{pick.randrange(10, 26):02d}-{pick.randrange(1, 13):02d}-{pick.randrange(1, 29):02d}"
        active = "true" if pick.random() < 0.82 else "false"
        owner = f"{_OWNERS[i % len(_OWNERS)]}@example.com"
        lines.append(
            f"ACC-{i:05d},{name},{city},{state},{phone},{website},"
            f"{pick.choice(_INDUSTRIES)},{revenue},{employees},{since},{active},{owner}"
        )
    return ("\n".join(lines) + "\n").encode()


def render_explorer(
    out: Path, skins: tuple[str, ...], sizes: tuple[tuple[int, int], ...] = EXPLORER_SIZES
) -> list[Path]:
    """Write ``data-<skin>-<width>x<height>.png`` for each skin and size (INT-056)."""
    app = QApplication.instance() or QApplication(["ui-screenshots"])
    written: list[Path] = []
    out.mkdir(parents=True, exist_ok=True)
    with (
        tempfile.TemporaryDirectory() as tmp,
        open_fake_services(Path(tmp) / "data", FakeTransport()) as services,
    ):
        client = services.registry.create_client("Acme Synthetic")
        workspace = services.workspaces.create(client.id, "Q4 migration").workspace
        source = Path(tmp) / "accounts.csv"
        source.write_bytes(accounts_csv())
        services.imports.import_csv(workspace.id, source, CsvOptions(), active_client=client.id)
        for skin in skins:
            shell = ShellPresenter(
                services.registry,
                services.workspaces,
                services.preferences,
                loaded=services.preferences.load().preferences,
                environ={},
                tables=services.mappings,
            )
            shell.select_client(client.id)
            shell.open_workspace(workspace.id)
            shell.set_theme(Theme(skin))
            presenter = DataPresenter(services.previews, services.profiles)
            window = MainWindow(shell, data=presenter)
            window.show()
            window.go("profile")
            page = window.findChild(DataPage)
            assert page is not None  # noqa: S101 - a script, not a check
            if not presenter.has_profile():
                presenter.profile_now()
            page.refresh()
            grid = page.findChild(QTableView, "dataGrid")
            assert grid is not None  # noqa: S101
            phone = presenter.visible_columns().index("Phone")
            grid.setCurrentIndex(grid.model().index(0, phone))
            grid.horizontalScrollBar().setValue(0)
            for width, height in sizes:
                # Twice: the first pass lets the layout drop the hidden docks' widths.
                for _ in range(2):
                    window.resize(width, height)
                    for _ in range(8):
                        app.processEvents()
                target = out / f"data-{skin}-{width}x{height}.png"
                window.grab().save(str(target))
                written.append(target)
            window.close()
            shell.shutdown()
    return written


def _contacts_csv() -> bytes:
    rows = [f"C-{i:04d},Contact {i},contact{i}@example.com" for i in range(1, 1_201)]
    return ("Legacy_Id,Full_Name,Email\n" + "\n".join(rows) + "\n").encode()


def render_home(
    out: Path, skins: tuple[str, ...], sizes: tuple[tuple[int, int], ...] = EXPLORER_SIZES
) -> list[Path]:
    """Write ``home-<skin>-<width>x<height>.png`` for each skin and size (INT-057)."""
    app = QApplication.instance() or QApplication(["ui-screenshots"])
    written: list[Path] = []
    out.mkdir(parents=True, exist_ok=True)
    with (
        tempfile.TemporaryDirectory() as tmp,
        open_fake_services(Path(tmp) / "data", FakeTransport()) as services,
    ):
        client = services.registry.create_client("Acme Synthetic")
        empty = services.workspaces.create(client.id, "Opportunities January").workspace
        contacts = services.workspaces.create(client.id, "Contacts cleanup").workspace
        main = services.workspaces.create(client.id, "Q4 migration").workspace
        files = Path(tmp) / "files"
        files.mkdir()
        (files / "contacts.csv").write_bytes(_contacts_csv())
        (files / "accounts.csv").write_bytes(accounts_csv())
        services.imports.import_csv(
            contacts.id, files / "contacts.csv", CsvOptions(), active_client=client.id
        )
        table = services.imports.import_csv(
            main.id, files / "accounts.csv", CsvOptions(), active_client=client.id
        ).table
        services.profiles.profile(main.id, table.id, ProfileOptions(), active_client=client.id)
        for skin in skins:
            shell = ShellPresenter(
                services.registry,
                services.workspaces,
                services.preferences,
                loaded=services.preferences.load().preferences,
                environ={},
                tables=services.mappings,
                imports=services.imports,
            )
            shell.select_client(client.id)
            for workspace in (empty, contacts, main):
                shell.open_workspace(workspace.id)
            shell.set_theme(Theme(skin))
            window = MainWindow(shell, data=DataPresenter(services.previews, services.profiles))
            window.show()
            window.go("home")
            recent = window.findChild(QTableWidget, "recentTable")
            if recent is not None:
                recent.selectRow(0)
            for width, height in sizes:
                for _ in range(2):
                    window.resize(width, height)
                    for _ in range(8):
                        app.processEvents()
                target = out / f"home-{skin}-{width}x{height}.png"
                window.grab().save(str(target))
                written.append(target)
            window.close()
            shell.shutdown()
    return written


def render_environments(
    out: Path, skins: tuple[str, ...], sizes: tuple[tuple[int, int], ...] = EXPLORER_SIZES
) -> list[Path]:
    """Write ``environments-<skin>-<width>x<height>.png`` for each skin and size (INT-058):
    the Environment Manager page on a synthetic sandbox signed in through the fake sf CLI."""
    from dataloaderpp.core.registry import ExpectedType
    from dataloaderpp.infrastructure.registry.store import REGISTRY_FILE
    from dataloaderpp.ui.connect_dialog import ConnectionController
    from dataloaderpp.ui.connect_view import (
        ConnectionBook,
        ConnectPresenter,
        Method,
    )
    from dataloaderpp.ui.environment_dock import EnvironmentDock
    from dataloaderpp.ui.environments import EnvironmentPresenter, NodeKind
    from tests.unit._connect_estate import FilePort
    from tests.unit._pkce_fakes import FakePrompt

    app = QApplication.instance() or QApplication(["ui-screenshots"])
    written: list[Path] = []
    out.mkdir(parents=True, exist_ok=True)
    with (
        tempfile.TemporaryDirectory() as tmp,
        open_fake_services(Path(tmp) / "data", FakeTransport()) as services,
    ):
        port = FilePort(services.data_dir / REGISTRY_FILE)
        port.leaf("PROD", ExpectedType.PRODUCTION)
        for alias in ("DEV", "QA"):
            port.leaf(alias)
        uat = port.leaf()
        port.leaf("Full Copy")
        registry = services.registry
        service = registry.create_family(port.client.id, "Service")
        registry.create_environment(service.id, "Agents", ExpectedType.SANDBOX)
        northwind = registry.create_client("Northwind")
        sales = registry.create_family(northwind.id, "Sales")
        registry.create_environment(sales.id, "PROD", ExpectedType.PRODUCTION)
        connect = ConnectPresenter(ConnectionBook(port), port.client_of)
        outcome = connect.connect(
            uat.id,
            Method.SF_CLI,
            alias="synthetic-uat",
            prompt=FakePrompt(),
            confirm=lambda _found: True,
        )
        connect.book.connected(outcome)
        connect.book.tested(connect.test(uat.id))
        controller = ConnectionController(connect)
        for skin in skins:
            shell = ShellPresenter(
                registry,
                services.workspaces,
                services.preferences,
                loaded=services.preferences.load().preferences,
                environ={},
                tables=services.mappings,
            )
            shell.select_client(port.client.id)
            shell.set_theme(Theme(skin))
            window = MainWindow(
                shell, EnvironmentPresenter(registry, connect.book), connections=controller
            )
            window.show()
            window.go("environments")
            dock = window.findChild(EnvironmentDock)
            if dock is not None:
                dock.collapse_all()
                dock.tree.expand(dock.index_for(port.client.id))
                dock.tree.expand(dock.index_for(port.family.id))
                dock.select(uat.id)
                dock.nodeSelected.emit(NodeKind.ENVIRONMENT.value, uat.id)
            for width, height in sizes:
                for _ in range(2):
                    window.resize(width, height)
                    for _ in range(8):
                        app.processEvents()
                target = out / f"environments-{skin}-{width}x{height}.png"
                window.grab().save(str(target))
                written.append(target)
            window.close()
            shell.shutdown()
        controller.shutdown()
    return written


def render(out: Path, skins: tuple[str, ...]) -> list[Path]:
    """Write ``<page>-<skin>.png`` for each page and skin; returns the files written."""
    app = QApplication.instance() or QApplication(["ui-screenshots"])
    written: list[Path] = []
    out.mkdir(parents=True, exist_ok=True)
    with (
        tempfile.TemporaryDirectory() as tmp,
        open_fake_services(Path(tmp) / "data", FakeTransport()) as services,
    ):
        client = services.registry.create_client("Acme Synthetic")
        workspace = services.workspaces.create(client.id, "Q4 migration").workspace
        source = Path(tmp) / "accounts.csv"
        source.write_bytes(_csv())
        services.imports.import_csv(workspace.id, source, CsvOptions(), active_client=client.id)
        for skin in skins:
            shell = ShellPresenter(
                services.registry,
                services.workspaces,
                services.preferences,
                loaded=services.preferences.load().preferences,
                environ={},
                tables=services.mappings,
            )
            shell.select_client(client.id)
            shell.open_workspace(workspace.id)
            shell.set_theme(Theme(skin))
            window = MainWindow(
                shell,
                data=DataPresenter(services.previews, services.profiles),
                prepare=PreparePresenter(services.previews, services.recipes),
            )
            window.resize(*SIZE)
            window.show()
            for page in PAGES:
                window.go(page)
                if page == "prepare":
                    prepare = window.findChild(PreparePage, "preparePage")
                    if prepare is not None:
                        prepare.add_step("trim", "Name")
                for _ in range(5):
                    app.processEvents()
                target = out / f"{page}-{skin}.png"
                window.grab().save(str(target))
                written.append(target)
            window.close()
            shell.shutdown()
    return written


_PREPARE_STATES = ("Virginia", "va", "Md.", "Pennsylvania", "Maryland", "New York", "Georgia", "md")


def _prepare_csv() -> bytes:
    rows = [
        f"ACC-{i:04d}, Account {i} ,{_PREPARE_STATES[i % len(_PREPARE_STATES)]},2024-0{i % 9 + 1}-1{i % 9}"
        for i in range(1, 241)
    ]
    rows += rows[:6]  # a few exact copies, so the dedupe step has groups to show
    return ("Legacy_Id,Name,BillingState,Created\n" + "\n".join(rows) + "\n").encode()


def _prepare_step(page: PreparePage, op: str, fields: dict[str, str]) -> None:
    page.add_step(op)
    for name, value in fields.items():
        picker = page.findChild(ColumnList, f"field_{name}")
        if picker is not None:
            picker.set_picked([part.strip() for part in value.split(",")])
            continue
        edit = page.findChild(QLineEdit, f"field_{name}")
        assert edit is not None, name  # noqa: S101 - a script, not a check
        edit.setText(value)
    apply = page.findChild(QPushButton, "applyButton")
    assert apply is not None  # noqa: S101
    apply.click()


def _prepare_editor_shots(
    app: QApplication,
    window: MainWindow,
    page: PreparePage,
    out: Path,
    skin: str,
    size: tuple[int, int],
) -> list[Path]:
    """The step editor open on a new cast step, with its error choice (INT-090), and on a
    filter with two condition cards and their counts (INT-091)."""
    written: list[Path] = []
    window.resize(*size)
    page.add_step("cast")
    picker = page.findChild(ColumnList, "field_columns")
    to = page.findChild(QComboBox, "field_to")
    assert picker is not None  # noqa: S101
    assert to is not None  # noqa: S101
    picker.set_picked(["Created"])
    to.setCurrentIndex(to.findData("integer"))
    page.flush_draft()
    for _ in range(8):
        app.processEvents()
    target = out / f"prepare-editor-{skin}-{size[0]}x{size[1]}.png"
    window.grab().save(str(target))
    written.append(target)
    page.add_step("filter_rows", "BillingState")
    value = page.findChild(QLineEdit, "conditionValue_1")
    if value is not None:
        value.setText("Maryland")
        add = page.findChild(QPushButton, "addConditionButton")
        assert add is not None  # noqa: S101
        add.click()
        column = page.findChild(QComboBox, "conditionColumn_2")
        test = page.findChild(QComboBox, "conditionTest_2")
        assert column is not None  # noqa: S101
        assert test is not None  # noqa: S101
        column.setCurrentIndex(column.findText("Name"))
        test.setCurrentIndex(test.findData("is_blank"))
        join = page.findChild(QComboBox, "field_join")
        assert join is not None  # noqa: S101
        join.setCurrentIndex(join.findData("any"))
        page.flush_draft()
        for _ in range(8):
            app.processEvents()
        target = out / f"prepare-filter-{skin}-{size[0]}x{size[1]}.png"
        window.grab().save(str(target))
        written.append(target)
    return written


def _prepare_shots(
    app: QApplication,
    window: MainWindow,
    out: Path,
    stem: str,
    sizes: tuple[tuple[int, int], ...],
) -> list[Path]:
    """The Prepare window as it stands, at each size (INT-076: before any step, after a
    trim)."""
    written = []
    for width, height in sizes:
        for _ in range(2):
            window.resize(width, height)
            for _ in range(8):
                app.processEvents()
        target = out / f"{stem}-{width}x{height}.png"
        window.grab().save(str(target))
        written.append(target)
    return written


def render_prepare(
    out: Path, skins: tuple[str, ...], sizes: tuple[tuple[int, int], ...] = EXPLORER_SIZES
) -> list[Path]:
    """Write ``prepare-<skin>-<width>x<height>.png`` for each skin and size (INT-059): a
    synthetic recipe of five steps with the map step open in the editor; and, at the first
    size, ``prepare-nosteps-`` and ``prepare-trim-`` (INT-076)."""
    app = QApplication.instance() or QApplication(["ui-screenshots"])
    written: list[Path] = []
    out.mkdir(parents=True, exist_ok=True)
    with (
        tempfile.TemporaryDirectory() as tmp,
        open_fake_services(Path(tmp) / "data", FakeTransport()) as services,
    ):
        client = services.registry.create_client("Acme Synthetic")
        workspace = services.workspaces.create(client.id, "Q4 migration").workspace
        source = Path(tmp) / "accounts.csv"
        source.write_bytes(_prepare_csv())
        services.imports.import_csv(workspace.id, source, CsvOptions(), active_client=client.id)
        for skin in skins:
            shell = ShellPresenter(
                services.registry,
                services.workspaces,
                services.preferences,
                loaded=services.preferences.load().preferences,
                environ={},
                tables=services.mappings,
            )
            shell.select_client(client.id)
            shell.open_workspace(workspace.id)
            shell.set_theme(Theme(skin))
            window = MainWindow(
                shell,
                data=DataPresenter(services.previews, services.profiles),
                prepare=PreparePresenter(services.previews, services.recipes),
            )
            window.show()
            window.go("prepare")
            page = window.findChild(PreparePage)
            assert page is not None  # noqa: S101
            written += _prepare_shots(app, window, out, f"prepare-nosteps-{skin}", sizes[:1])
            _prepare_step(page, "trim", {"columns": "Name"})
            written += _prepare_shots(app, window, out, f"prepare-trim-{skin}", sizes[:1])
            _prepare_step(page, "blank_to_null", {"columns": "BillingState"})
            page.add_step("map_values")
            columns = page.findChild(ColumnList, "field_columns")
            add = page.findChild(QPushButton, "addMappingButton")
            table = page.findChild(QTableWidget, "field_mapping")
            assert columns is not None  # noqa: S101
            assert add is not None  # noqa: S101
            assert table is not None  # noqa: S101
            columns.set_picked(["BillingState"])
            for row, (old, new) in enumerate(
                (("va", "Virginia"), ("Md.", "Maryland"), ("md", "Maryland"))
            ):
                add.click()
                table.setItem(row, 0, QTableWidgetItem(old))
                table.setItem(row, 1, QTableWidgetItem(new))
            apply = page.findChild(QPushButton, "applyButton")
            assert apply is not None  # noqa: S101
            apply.click()
            _prepare_step(page, "parse_date", {"columns": "Created"})
            _prepare_step(page, "deduplicate_exact", {"keys": "Legacy_Id"})
            steps = page.findChild(QListWidget, "stepsList")
            assert steps is not None  # noqa: S101
            steps.setCurrentRow(2)
            for width, height in sizes:
                for _ in range(2):
                    window.resize(width, height)
                    for _ in range(8):
                        app.processEvents()
                target = out / f"prepare-{skin}-{width}x{height}.png"
                window.grab().save(str(target))
                written.append(target)
            written += _prepare_editor_shots(app, window, page, out, skin, sizes[0])
            window.close()
            shell.shutdown()
    return written


_QUERY: str = (
    "SELECT Id, Name, BillingState\n"
    "FROM Account\n"
    "WHERE BillingState IN ('VA', 'MD')\n"
    "  AND CreatedDate = LAST_N_DAYS:90\n"
    "ORDER BY Name\n"
    "LIMIT 250"
)


def _settle(app: QApplication, page: QueryPage) -> None:
    """Let the page's worker (a connect or a run) finish and its result show."""
    for _ in range(400):
        app.processEvents()
        if page._worker is None:
            return
        time.sleep(0.01)


def render_query(
    out: Path, skins: tuple[str, ...], sizes: tuple[tuple[int, int], ...] = EXPLORER_SIZES
) -> list[Path]:
    """Write ``query-<skin>-<width>x<height>.png`` for each skin and size (INT-060): a
    production environment read through a scripted reader (250 synthetic accounts), the
    Account object open in the explorer and two rows picked."""
    from tests.gui.test_query_page import Opened

    app = QApplication.instance() or QApplication(["ui-screenshots"])
    written: list[Path] = []
    out.mkdir(parents=True, exist_ok=True)
    with (
        tempfile.TemporaryDirectory() as tmp,
        open_fake_services(Path(tmp) / "data", FakeTransport()) as services,
    ):
        client = services.registry.create_client("Acme Synthetic")
        workspace = services.workspaces.create(client.id, "Q4 migration").workspace
        for skin in skins:
            shell = ShellPresenter(
                services.registry,
                services.workspaces,
                services.preferences,
                loaded=services.preferences.load().preferences,
                environ={},
                tables=services.mappings,
            )
            shell.select_client(client.id)
            shell.open_workspace(workspace.id)
            shell.set_theme(Theme(skin))
            window = MainWindow(shell, query=QueryPresenter(Opened(services, 250)))
            window.show()
            window.go("query")
            page = window.findChild(QueryPage)
            assert page is not None  # noqa: S101
            page.show_workspace(workspace.id, client.id)
            page.set_environment("env_prod", "Acme Synthetic / Sales / PROD", production=True)
            _settle(app, page)
            tree = page.findChild(QTreeWidget, "objectTree")
            editor = page.findChild(QPlainTextEdit, "soqlEditor")
            run = page.findChild(QPushButton, "runButton")
            grid = page.findChild(QTableView, "resultsGrid")
            assert tree is not None  # noqa: S101
            assert editor is not None  # noqa: S101
            assert run is not None  # noqa: S101
            assert grid is not None  # noqa: S101
            account = tree.topLevelItem(0)
            if account is not None:
                tree.expandItem(account)
            editor.setPlainText(_QUERY)
            run.click()
            _settle(app, page)
            grid.selectRow(1)
            grid.selectionModel().select(
                grid.model().index(2, 0),
                QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows,
            )
            for width, height in sizes:
                for _ in range(2):
                    window.resize(width, height)
                    for _ in range(8):
                        app.processEvents()
                target = out / f"query-{skin}-{width}x{height}.png"
                window.grab().save(str(target))
                written.append(target)
            page.shutdown()
            window.close()
            shell.shutdown()
    return written


_MAP_COLUMNS = (
    "Legacy Key",
    "Account Name",
    "Parent Key",
    "Tier",
    "Annual Revenue",
    "Rating Score",
    "Owner Email",
    "Fax",
    "Created",
)


def _map_csv() -> bytes:
    rows = [
        f"NW-{i:04d},Account {i},NW-{i // 10:04d},Gold,{i * 1000},{i % 10},"
        f"owner{i % 4}@example.com,,2024-0{i % 9 + 1}-1{i % 9}"
        for i in range(1, 121)
    ]
    return (",".join(_MAP_COLUMNS) + "\n" + "\n".join(rows) + "\n").encode()


def render_map(
    out: Path, skins: tuple[str, ...], sizes: tuple[tuple[int, int], ...] = EXPLORER_SIZES
) -> list[Path]:
    """Write ``map-<skin>-<width>x<height>.png`` for each skin and size (INT-062): a
    synthetic 9-column accounts table mapped to the test suite's Account describe, after
    Auto-suggest, with the key and one suggestion kept, a lookup chosen and a suggestion
    picked in the inspector."""
    from tests.unit.test_mapping_view import Schema

    app = QApplication.instance() or QApplication(["ui-screenshots"])
    written: list[Path] = []
    out.mkdir(parents=True, exist_ok=True)
    with (
        tempfile.TemporaryDirectory() as tmp,
        open_fake_services(Path(tmp) / "data", FakeTransport()) as services,
    ):
        client = services.registry.create_client("Acme Synthetic")
        workspace = services.workspaces.create(client.id, "Q4 migration").workspace
        source = Path(tmp) / "accounts.csv"
        source.write_bytes(_map_csv())
        services.imports.import_csv(workspace.id, source, CsvOptions(), active_client=client.id)
        session = TargetSession(schema=Schema())
        for skin in skins:
            shell = ShellPresenter(
                services.registry,
                services.workspaces,
                services.preferences,
                loaded=services.preferences.load().preferences,
                environ={},
                tables=services.mappings,
            )
            shell.select_client(client.id)
            shell.open_workspace(workspace.id)
            shell.set_theme(Theme(skin))
            presenter = MappingPresenter(
                services.mappings, services.previews, lambda _env, _sign_in: session
            )
            window = MainWindow(shell, mapping=presenter)
            window.show()
            window.go("map")
            page = window.findChild(MappingPage)
            assert page is not None  # noqa: S101
            page.show_workspace(workspace.id, client.id)
            page.set_environment("env_uat", "Acme Synthetic / Sales / UAT")
            tables = presenter.tables()
            page.choose_table(tables[0][0])
            presenter.set_object("Account", "upsert")
            presenter.set_external_id("Legacy_Key__c")
            presenter.auto_suggest()
            presenter.accept("Legacy Key")
            presenter.accept("Annual Revenue")
            presenter.set_target("Parent Key", "ParentId")
            presenter.link("Account Name", "Name")
            presenter.link("Tier", "Type")
            page.refresh()
            canvas = page.canvas
            canvas.linkPicked.emit("Tier", "Type")
            canvas.lane.picked.emit("Tier", "Type")

            def settle(width: int, height: int, window: MainWindow = window) -> None:
                for _ in range(2):
                    window.resize(width, height)
                    for _ in range(8):
                        app.processEvents()

            for width, height in sizes:
                settle(width, height)
                target = out / f"map-{skin}-{width}x{height}.png"
                window.grab().save(str(target))
                written.append(target)
            width, height = sizes[len(sizes) // 2]
            settle(width, height)
            tabs = page.findChild(QTabBar, "mapViewTabs")
            assert tabs is not None  # noqa: S101
            tabs.setCurrentIndex(1)
            settle(width, height)
            target = out / f"map-grid-{skin}-{width}x{height}.png"
            window.grab().save(str(target))
            written.append(target)
            tabs.setCurrentIndex(0)
            canvas.field_search.setText("type")
            settle(width, height)
            field = canvas.item(canvas.fields, "Sub_Type__c")
            source = canvas.item(canvas.sources, "Tier")
            if field is not None and source is not None:
                port = canvas.fields.viewport()
                spot = port.mapToGlobal(canvas.fields.visualItemRect(field).center())
                canvas.drag_move("Tier", spot)
                settle(width, height)
                target = out / f"map-drag-{skin}-{width}x{height}.png"
                window.grab().save(str(target))
                written.append(target)
            window.close()
            shell.shutdown()
    return written


_VALIDATE_COLUMNS = ("Legacy Key", "Company", "Score", "Tier", "Parent Key")


def _validate_csv(rows: int = 240) -> bytes:
    """Synthetic accounts with a few of each finding: two rows share a key, three leave the
    name blank, two scores aren't numbers, eighteen have too many decimals, nine use a type
    the org doesn't have, and twelve name a parent key that offline checks can't look up."""
    lines = []
    for i in range(1, rows + 1):
        key = "NW-0037" if i == 38 else f"NW-{i:04d}"
        company = "" if i in (51, 120, 199) else f"Account {i}"
        score = "n/a" if i in (77, 160) else ("12.345" if i % 13 == 0 else f"{i % 90}.5")
        tier = "Reseller" if i % 26 == 5 else ("Partner" if i % 3 == 0 else "Customer")
        parent = f"NW-{i // 20:04d}" if i % 20 == 7 else ""
        lines.append(f"{key},{company},{score},{tier},{parent}")
    return (",".join(_VALIDATE_COLUMNS) + "\n" + "\n".join(lines) + "\n").encode()


def render_validate(
    out: Path, skins: tuple[str, ...], sizes: tuple[tuple[int, int], ...] = EXPLORER_SIZES
) -> list[Path]:
    """Write ``validate-<skin>-<width>x<height>.png`` for each skin and size (INT-063): a
    synthetic 240-row accounts table checked offline against a saved upsert mapping, with
    the scores that aren't numbers picked, so their cells show washed."""
    from dataloaderpp.core.mapping import Mapping
    from dataloaderpp.ui.validation_page import ValidationPage
    from dataloaderpp.ui.validation_view import ValidationPresenter
    from tests.unit.test_mapping_view import Schema

    app = QApplication.instance() or QApplication(["ui-screenshots"])
    written: list[Path] = []
    out.mkdir(parents=True, exist_ok=True)
    with (
        tempfile.TemporaryDirectory() as tmp,
        open_fake_services(Path(tmp) / "data", FakeTransport()) as services,
    ):
        client = services.registry.create_client("Acme Synthetic")
        workspace = services.workspaces.create(client.id, "Q4 migration").workspace
        source = Path(tmp) / "accounts.csv"
        source.write_bytes(_validate_csv())
        services.imports.import_csv(workspace.id, source, CsvOptions(), active_client=client.id)
        mapping = Mapping.model_validate(
            {
                "mapping_id": "account-upsert",
                "object": "Account",
                "operation": "upsert",
                "external_id_field": "Legacy_Key__c",
                "fields": [
                    {"target": "Legacy_Key__c", "source": "Legacy Key"},
                    {"target": "Name", "source": "Company"},
                    {"target": "Rating_Score__c", "source": "Score"},
                    {"target": "Type", "source": "Tier"},
                    {
                        "target": "ParentId",
                        "source": "Parent Key",
                        "lookup": {"object": "Account", "field": "Legacy_Key__c"},
                    },
                ],
            }
        )
        services.mappings.save(workspace.id, mapping, active_client=client.id)
        session = TargetSession(schema=Schema())
        for skin in skins:
            shell = ShellPresenter(
                services.registry,
                services.workspaces,
                services.preferences,
                loaded=services.preferences.load().preferences,
                environ={},
                tables=services.mappings,
            )
            shell.select_client(client.id)
            shell.open_workspace(workspace.id)
            shell.set_theme(Theme(skin))
            presenter = ValidationPresenter(
                services.validation,
                services.mappings,
                services.previews,
                lambda _env, _sign_in: session,
                services.exports,
                services.load_ready,
            )
            window = MainWindow(shell, validation=presenter)
            window.show()
            window.go("validate")
            page = window.findChild(ValidationPage)
            assert page is not None  # noqa: S101
            page.show_workspace(workspace.id, client.id)
            page.set_environment("env_uat", "Acme Synthetic / Sales / UAT")
            said: list[str] = []
            page.message.connect(said.append)
            page.run_checks()
            _until(app, lambda said=said: any(w.startswith("Checked ") for w in said))
            codes = [line.code for line in presenter.issues()]
            issues = page.findChild(QListWidget, "valIssues")
            assert issues is not None  # noqa: S101
            issues.setCurrentRow(codes.index("not_a_number"))

            def settle(width: int, height: int, window: MainWindow = window) -> None:
                for _ in range(2):
                    window.resize(width, height)
                    for _ in range(8):
                        app.processEvents()

            for width, height in sizes:
                settle(width, height)
                target = out / f"validate-{skin}-{width}x{height}.png"
                window.grab().save(str(target))
                written.append(target)
            window.close()
            shell.shutdown()
    return written


def _pick_job(jobs: QTableWidget, job_id: str) -> None:
    for row in range(jobs.rowCount()):
        item = jobs.item(row, 0)
        if item is not None and item.data(Qt.ItemDataRole.UserRole) == job_id:
            jobs.setCurrentCell(row, 0)


def render_jobs(
    out: Path, skins: tuple[str, ...], sizes: tuple[tuple[int, int], ...] = EXPLORER_SIZES
) -> list[Path]:
    """Write ``jobs-<skin>-<width>x<height>.png`` for each skin and size, and
    ``jobs-errors-<skin>`` and ``jobs-timeline-<skin>`` at the first size (INT-064): four
    synthetic jobs on a five-row plan (one partial, one clean, one Bulk job still running
    and one ended Bulk job), with the partial one picked. ``jobs-bulk-errors-<skin>`` picks
    the ended Bulk job, whose errors come from its rebuilt upload (INT-071).
    ``jobs-where-rows-went-<skin>`` is the partial job's drop-off tab on its Waterfall
    (INT-133, INT-150) and ``jobs-where-rows-reasons-<skin>`` the same tab on Reasons.
    Nothing reaches Salesforce."""
    import tests.plan_setup as plan_setup
    from dataloaderpp.application.drop_off import DropOffService
    from dataloaderpp.core.journal import JobApi
    from dataloaderpp.infrastructure.preferences import PreferencesStore
    from dataloaderpp.ui.jobs_page import JobsPage
    from dataloaderpp.ui.jobs_view import JobsPresenter
    from tests.unit.test_collections_run import committed, failed, rolled_back
    from tests.unit.test_reconcile_service import BULK_TARGET, BULK_UPLOAD, FIVE, Setup

    class Uploads:
        def rebuild_bulk(
            self, workspace_id: str, job_id: str, *, active_client: str | None
        ) -> tuple[IngestTarget, IngestUpload]:
            return BULK_TARGET, BULK_UPLOAD

    app = QApplication.instance() or QApplication(["ui-screenshots"])
    written: list[Path] = []
    out.mkdir(parents=True, exist_ok=True)
    plan_setup.CSV = FIVE
    with tempfile.TemporaryDirectory() as tmp:
        setup = Setup(Path(tmp))
        try:
            setup.collections_job(
                (committed(1), committed(2)), (committed(3), committed(4)), (committed(5),)
            )
            ended_bulk = setup.bulk_job()
            running = setup.start(JobApi.BULK_INGEST)
            setup.jobs.begin_submit(setup.workspace.id, running, active_client=setup.client.id)
            setup.jobs.submitted(
                setup.workspace.id, running, "7505g00000ABCDEAAA", active_client=setup.client.id
            )
            partial = setup.collections_job(
                (committed(1), committed(2)), (failed(3), rolled_back(4)), (committed(5),)
            )
            for skin in skins:
                store = PreferencesStore(Path(tmp) / f"prefs-{skin}" / "preferences.toml")
                shell = ShellPresenter(
                    setup.registry,
                    setup.workspaces,
                    store,
                    loaded=store.load().preferences,
                    environ={},
                )
                shell.select_client(setup.client.id)
                shell.open_workspace(setup.workspace.id)
                shell.set_theme(Theme(skin))
                drop_off = DropOffService(
                    setup.workspaces,
                    setup.files,
                    jobs=setup.jobs,
                    plans=setup.plans,
                    reconciler=setup.reconciler,
                )
                presenter = JobsPresenter(
                    setup.jobs,
                    setup.plans,
                    setup.reconciler,
                    setup.registry,
                    Uploads(),
                    drop_off=drop_off,
                )
                window = MainWindow(shell, jobs=presenter)
                window.show()
                window.go("jobs")
                page = window.findChild(JobsPage)
                assert page is not None  # noqa: S101
                page.show_workspace(setup.workspace.id, setup.client.id)
                jobs = page.findChild(QTableWidget, "jobsList")
                assert jobs is not None  # noqa: S101
                _pick_job(jobs, partial)
                tabs = page.findChild(QTabBar, "jobTabs")
                assert tabs is not None  # noqa: S101

                def settle(width: int, height: int, window: MainWindow = window) -> None:
                    for _ in range(2):
                        window.resize(width, height)
                        for _ in range(8):
                            app.processEvents()

                for width, height in sizes:
                    tabs.setCurrentIndex(0)
                    settle(width, height)
                    target = out / f"jobs-{skin}-{width}x{height}.png"
                    window.grab().save(str(target))
                    written.append(target)
                width, height = sizes[0]
                for index, name in ((1, "errors"), (2, "where-rows-went"), (4, "timeline")):
                    tabs.setCurrentIndex(index)
                    settle(width, height)
                    target = out / f"jobs-{name}-{skin}-{width}x{height}.png"
                    window.grab().save(str(target))
                    written.append(target)
                tabs.setCurrentIndex(2)
                reasons = page.findChild(QRadioButton, "dropOffReasonsMode")
                assert reasons is not None  # noqa: S101
                reasons.setChecked(True)
                settle(width, height)
                target = out / f"jobs-where-rows-reasons-{skin}-{width}x{height}.png"
                window.grab().save(str(target))
                written.append(target)
                waterfall = page.findChild(QRadioButton, "dropOffWaterfallMode")
                assert waterfall is not None  # noqa: S101
                waterfall.setChecked(True)
                _pick_job(jobs, ended_bulk)
                tabs.setCurrentIndex(1)
                settle(width, height)
                target = out / f"jobs-bulk-errors-{skin}-{width}x{height}.png"
                window.grab().save(str(target))
                written.append(target)
                page.shutdown()
                window.close()
                shell.shutdown()
        finally:
            setup.close()
    return written


def render_advisor(
    out: Path, skins: tuple[str, ...], sizes: tuple[tuple[int, int], ...] = EXPLORER_SIZES
) -> list[Path]:
    """Write ``advisor-<skin>-<width>x<height>.png`` for each skin and size, and
    ``advisor-rules-<skin>`` at the first size with every card's rule IDs shown (INT-065):
    Account and Contact upserted into a synthetic target, advised from its schema snapshot,
    so no request is made and nothing reaches Salesforce."""
    from dataloaderpp.core.models import Operation
    from dataloaderpp.infrastructure.preferences import PreferencesStore
    from dataloaderpp.ui.advisor_page import AdvisorPage
    from dataloaderpp.ui.advisor_view import AdvisorPresenter
    from tests.unit.test_reconcile_service import Setup
    from tests.unit.test_ui_advisor_view import FakeMappings, FakeSources, FakeTables

    app = QApplication.instance() or QApplication(["ui-screenshots"])
    written: list[Path] = []
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        setup = Setup(Path(tmp))
        try:
            for skin in skins:
                store = PreferencesStore(Path(tmp) / f"prefs-{skin}" / "preferences.toml")
                shell = ShellPresenter(
                    setup.registry,
                    setup.workspaces,
                    store,
                    loaded=store.load().preferences,
                    environ={},
                )
                shell.select_client(setup.client.id)
                shell.open_workspace(setup.workspace.id)
                shell.set_theme(Theme(skin))
                presenter = AdvisorPresenter(FakeTables(), FakeMappings(), FakeSources())
                window = MainWindow(shell, advisor=presenter)
                window.show()
                window.go("advisor")
                page = window.findChild(AdvisorPage)
                assert page is not None  # noqa: S101
                page.show_workspace("ws_1", "cl_1")
                page.set_environment("env_uat", "Northwind / Sales / UAT")
                for index, (name, records) in enumerate((("Account", 12_000), ("Contact", 48_000))):
                    if index:
                        presenter.add_row()
                    presenter.set_name(index, name)
                    presenter.set_records(index, records)
                    presenter.set_operation(index, Operation.UPSERT)
                presenter.advise_now()
                page.refresh()

                def settle(width: int, height: int, window: MainWindow = window) -> None:
                    for _ in range(2):
                        window.resize(width, height)
                        for _ in range(8):
                            app.processEvents()

                for width, height in sizes:
                    settle(width, height)
                    target = out / f"advisor-{skin}-{width}x{height}.png"
                    window.grab().save(str(target))
                    written.append(target)
                width, height = sizes[0]
                for button in page.findChildren(QPushButton):
                    if button.objectName().startswith("advCardRules_"):
                        button.click()
                settle(width, height)
                target = out / f"advisor-rules-{skin}-{width}x{height}.png"
                window.grab().save(str(target))
                written.append(target)
                page.shutdown()
                window.close()
                shell.shutdown()
        finally:
            setup.close()
    return written


def render_mask(
    out: Path, skins: tuple[str, ...], sizes: tuple[tuple[int, int], ...] = EXPLORER_SIZES
) -> list[Path]:
    """Write ``mask-fields``, ``mask-policy`` and ``mask-gate`` for each skin at the first
    size (INT-144, boards 41 to 43): a made-up Contact table scanned, the SSN field picked in
    the side panel, masked with approved test fixtures and checked by the gate. No record
    value is drawn and nothing reaches Salesforce."""
    from dataloaderpp.infrastructure.preferences import PreferencesStore
    from dataloaderpp.ui.mask_page import MaskPage
    from tests.unit.test_masking_strategies import POLICY_TOML
    from tests.unit.test_ui_mask_view import Bench

    app = QApplication.instance() or QApplication(["ui-screenshots"])
    written: list[Path] = []
    out.mkdir(parents=True, exist_ok=True)
    width, height = sizes[0]
    for skin in skins:
        with tempfile.TemporaryDirectory() as tmp:
            bench = Bench(Path(tmp))
            try:
                bench.services.policies.replace(bench.client.id, POLICY_TOML)
                store = PreferencesStore(Path(tmp) / "prefs" / "preferences.toml")
                shell = ShellPresenter(
                    bench.services.registry,
                    bench.services.workspaces,
                    store,
                    loaded=store.load().preferences,
                    environ={},
                )
                shell.select_client(bench.client.id)
                shell.open_workspace(bench.workspace.id)
                shell.set_theme(Theme(skin))
                window = MainWindow(shell, mask=bench.presenter())
                window.show()
                window.go("mask")
                page = window.findChild(MaskPage)
                assert page is not None  # noqa: S101
                presenter = page.presenter
                presenter.scan()
                presenter.create_key()
                presenter.add_fixtures(bench.fixtures)
                page.refresh()
                page.select_field("SSN__c")

                def shot(name: str, window: MainWindow = window, skin: str = skin) -> None:
                    for _ in range(2):
                        window.resize(width, height)
                        for _ in range(8):
                            app.processEvents()
                    target = out / f"{name}-{skin}-{width}x{height}.png"
                    window.grab().save(str(target))
                    written.append(target)

                shot("mask-fields")
                presenter.run()
                page.refresh()
                page.show_segment("policy")
                shot("mask-policy")
                presenter.verify()
                page.refresh()
                page.show_segment("gate")
                shot("mask-gate")
                page.shutdown()
                window.close()
                shell.shutdown()
            finally:
                bench.store.close()
    return written


def render_quick_load(
    out: Path, skins: tuple[str, ...], sizes: tuple[tuple[int, int], ...] = EXPLORER_SIZES
) -> list[Path]:
    """Write ``quick_load-<skin>-<width>x<height>.png`` for each skin and size at the
    approval step, as this window shows it (no load runner yet, so Run stays off with its
    reason), and at the first size the mapping step, a check that blocks, the production
    and strict privacy banners, and ``quick_load-ready`` with a fake runner and the code
    typed (INT-044 part 2); ``quick_load-unknown`` and ``quick_load-unknown-accepted`` show
    a check that left one row unknown, before and after the on-screen confirm (INT-069). A synthetic sandbox and file; the check reads cached metadata
    only, so no request is made and nothing reaches Salesforce."""
    from tests.unit.test_ui_quick_load_view import Setup

    app = QApplication.instance() or QApplication(["ui-screenshots"])
    written: list[Path] = []
    out.mkdir(parents=True, exist_ok=True)
    for skin in skins:
        with tempfile.TemporaryDirectory() as tmp:
            setup = Setup(Path(tmp))
            try:
                written += _quick_load_shots(app, out, skin, sizes, setup)
            finally:
                setup.close()
    return written


def render_plan_load(
    out: Path, skins: tuple[str, ...], sizes: tuple[tuple[int, int], ...] = EXPLORER_SIZES
) -> list[Path]:
    """Write ``plan_load-<skin>-<width>x<height>.png`` for each skin and size: the Load step
    with Plan this load open on a table Validate handed on (INT-088), before the check; and
    at the first size ``plan_load-ready``, after the check with a fake runner and the code
    typed, so Run in the step footer is on. A synthetic sandbox and file; the check reads
    cached metadata only, so no request is made and nothing reaches Salesforce."""
    from dataloaderpp.application.jobs import ReconcileService
    from dataloaderpp.infrastructure.preferences import PreferencesStore
    from dataloaderpp.ui.jobs_view import JobsPresenter
    from dataloaderpp.ui.plan_load_panel import PlanLoadPanel
    from dataloaderpp.ui.validation_view import HandOff
    from tests.unit._workbench import ACCOUNT
    from tests.unit.test_ui_quick_load_view import Setup

    app = QApplication.instance() or QApplication(["ui-screenshots"])
    written: list[Path] = []
    out.mkdir(parents=True, exist_ok=True)
    for skin in skins:
        with tempfile.TemporaryDirectory() as tmp:
            setup = Setup(Path(tmp))
            try:
                store = PreferencesStore(Path(tmp) / "prefs" / "preferences.toml")
                shell = ShellPresenter(
                    setup.registry,
                    setup.workspaces,
                    store,
                    loaded=store.load().preferences,
                    environ={},
                )
                shell.select_client(setup.client.id)
                shell.open_workspace(setup.workspace.id)
                shell.set_theme(Theme(skin))
                reconciler = ReconcileService(
                    setup.jobs, setup.plans, setup.workspaces, setup.files
                )
                jobs = JobsPresenter(setup.jobs, setup.plans, reconciler, setup.registry)
                window = MainWindow(shell, jobs=jobs, plan_load=setup.presenter())
                window.show()
                panel = window.findChild(PlanLoadPanel)
                assert panel is not None  # noqa: S101
                panel.set_environment(setup.sandbox.id, "Northwind / Northwind Corp / NW UAT")
                target = setup.target()
                table = setup.quick.import_file(setup.ws, setup.clean, active_client=setup.cid)
                mapping = setup.quick.suggest(
                    setup.ws, table.id, target, ACCOUNT, active_client=setup.cid
                )
                saved = setup.quick.save_mapping(setup.ws, mapping, active_client=setup.cid)
                panel.open_hand_off(HandOff(table, mapping, saved.version, 1))
                window.go("jobs")

                def shot(
                    name: str,
                    width: int,
                    height: int,
                    window: MainWindow = window,
                    skin: str = skin,
                ) -> None:
                    for _ in range(2):
                        window.resize(width, height)
                        for _ in range(8):
                            app.processEvents()
                    path = out / f"{name}-{skin}-{width}x{height}.png"
                    window.grab().save(str(path))
                    written.append(path)

                for size in sizes:
                    shot("plan_load", *size)
                check = panel.findChild(QPushButton, "planLoadCheck")
                assert check is not None  # noqa: S101
                check.click()
                panel.wait()
                approval = panel.presenter.approval()
                typed = panel.findChild(QLineEdit, "planLoadTyped")
                if approval is not None and typed is not None:
                    typed.setText(approval.phrase)
                shot("plan_load-ready", *sizes[0])
                panel.shutdown()
                window.close()
                shell.shutdown()
            finally:
                setup.close()
    return written


def _quick_load_shots(  # noqa: C901 - one skin's six scenes
    app: QCoreApplication,
    out: Path,
    skin: str,
    sizes: tuple[tuple[int, int], ...],
    setup: Any,
) -> list[Path]:
    from dataloaderpp.infrastructure.preferences import PreferencesStore
    from dataloaderpp.ui.quick_load_page import QuickLoadPage

    written: list[Path] = []
    tmp = setup.tmp
    label = "Northwind / Northwind Corp / NW UAT"

    def window_for(*, runner: bool) -> tuple[MainWindow, Any, Any]:
        store = PreferencesStore(tmp / f"prefs-{skin}-{runner}" / "preferences.toml")
        shell = ShellPresenter(
            setup.registry, setup.workspaces, store, loaded=store.load().preferences, environ={}
        )
        shell.select_client(setup.client.id)
        shell.open_workspace(setup.workspace.id)
        shell.set_theme(Theme(skin))
        window = MainWindow(shell, quick_load=setup.presenter(runner=runner))
        window.show()
        window.go("quick_load")
        page = window.findChild(QuickLoadPage)
        assert page is not None  # noqa: S101
        page.set_environment(setup.sandbox.id, label)
        page.pick_file = lambda: str(setup.clean)  # type: ignore[method-assign]
        return window, shell, page

    def settle(window: MainWindow, width: int, height: int) -> None:
        for _ in range(2):
            window.resize(width, height)
            for _ in range(8):
                app.processEvents()

    def press(page: Any) -> None:
        page.findChild(QPushButton, "qlNext").click()
        _until(app, lambda: not page.busy)
        for _ in range(4):
            app.processEvents()

    def shot(window: MainWindow, name: str, width: int, height: int) -> None:
        settle(window, width, height)
        target = out / f"{name}-{skin}-{width}x{height}.png"
        window.grab().save(str(target))
        written.append(target)

    def to_target(page: Any) -> None:
        page.findChild(QComboBox, "qlObject").setCurrentText("Account")
        press(page)

    def close(window: MainWindow, shell: Any, page: Any) -> None:
        page.shutdown()
        window.close()
        shell.shutdown()

    width, height = sizes[0]
    # The approval step as this window shows it, at each size.
    window, shell, page = window_for(runner=False)
    to_target(page)
    press(page)  # file
    shot(window, "quick_load-mapping", width, height)
    press(page)  # mapping
    press(page)  # check
    approval = page.presenter.approval()
    if approval is not None:
        page.findChild(QLineEdit, "qlTyped").setText(approval.phrase)
    for size in sizes:
        shot(window, "quick_load", *size)
    close(window, shell, page)
    # Ready to run, with a fake runner.
    window, shell, page = window_for(runner=True)
    to_target(page)
    press(page)
    press(page)
    press(page)
    approval = page.presenter.approval()
    if approval is not None:
        page.findChild(QLineEdit, "qlTyped").setText(approval.phrase)
    shot(window, "quick_load-ready", width, height)
    close(window, shell, page)
    # A check that blocks: the workbench's own file maps no required name.
    window, shell, page = window_for(runner=False)
    page.pick_file = lambda: str(tmp / "accounts.csv")
    to_target(page)
    press(page)
    press(page)
    press(page)
    shot(window, "quick_load-check", width, height)
    close(window, shell, page)
    # INT-069: a check that leaves one row unknown waits for the on-screen confirm, then
    # the approval lists the accepted unknown result with the warnings.
    from tests.unit.test_quick_load_service import _with_unknown

    window, shell, page = window_for(runner=False)
    real = page.presenter.check_job

    def unknown_job() -> Callable[[], Any]:
        job = real()
        return lambda: (lambda result: (result[0], _with_unknown(result[1])))(job())

    page.presenter.check_job = unknown_job
    to_target(page)
    press(page)
    press(page)
    press(page)
    shot(window, "quick_load-unknown", width, height)
    page.findChild(QCheckBox, "qlUnknownAccept").setChecked(True)
    press(page)
    shot(window, "quick_load-unknown-accepted", width, height)
    close(window, shell, page)
    # Production and strict privacy, each its own blocked state.
    window, shell, page = window_for(runner=False)
    page.set_environment(setup.production.id, "Northwind / Northwind Corp / NW Prod")
    to_target(page)
    shot(window, "quick_load-production", width, height)
    page.set_environment(setup.sandbox.id, label)
    setup.gate.on = True
    to_target(page)
    shot(window, "quick_load-strict", width, height)
    setup.gate.on = False
    close(window, shell, page)
    return written


def _until(app: QCoreApplication, done: Callable[[], bool], seconds: float = 10.0) -> None:
    stop = time.monotonic() + seconds
    while not done() and time.monotonic() < stop:
        app.processEvents()
        time.sleep(0.01)
    for _ in range(8):
        app.processEvents()


def _grab(app: QCoreApplication, dialog: QDialog, target: Path) -> Path:
    for _ in range(16):
        app.processEvents()
    dialog.grab().save(str(target))
    return target


def render_connect(out: Path, skins: tuple[str, ...]) -> list[Path]:
    """Write ``connect-<state>-<skin>.png`` and ``rebind-<skin>.png`` for each skin (INT-061):
    the Connect dialog choosing, verifying, confirming the org and stopped with its details
    open, then the Rebind dialog, over a synthetic registry and fake sign-in openers."""
    app = QApplication.instance() or QApplication(["ui-screenshots"])
    written: list[Path] = []
    out.mkdir(parents=True, exist_ok=True)
    for name in skins:
        with tempfile.TemporaryDirectory() as tmp:
            written += _connect_shots(app, out, name, Path(tmp))
    return written


def _connect_shots(app: QCoreApplication, out: Path, name: str, tmp: Path) -> list[Path]:
    from dataloaderpp.core.signin import ConnectedAppBlockedError
    from dataloaderpp.infrastructure.registry.store import REGISTRY_FILE
    from dataloaderpp.ui import theme as qt_theme
    from dataloaderpp.ui.connect_dialog import ConnectDialog, ConnectionController, RebindDialog
    from dataloaderpp.ui.connect_view import ConnectionBook, ConnectPresenter, declared_line
    from dataloaderpp.ui.skins import SKINS as SKIN_SET
    from dataloaderpp.ui.skins import SkinId
    from tests.unit._connect_estate import FilePort
    from tests.unit._signin_fakes import ORG_ID, FakeSession

    skin = SKIN_SET[SkinId(name)]
    written: list[Path] = []
    port = FilePort(tmp / REGISTRY_FILE)
    uat = port.leaf()
    controller = ConnectionController(ConnectPresenter(ConnectionBook(port), port.client_of))

    def dialog_for(leaf: Environment) -> ConnectDialog:
        crumb = f"Acme Synthetic / Acme Core / {leaf.alias}"
        made = ConnectDialog(controller, leaf.id, crumb, declared_line(leaf))
        qt_theme.apply_to(made, skin)
        made.set_skin(skin)
        made.show()
        return made

    def sign_in_with_sf(dialog: ConnectDialog) -> None:
        dialog.set_method(Method.SF_CLI)
        alias = dialog.findChild(QLineEdit, "sfAlias")
        go = dialog.findChild(QPushButton, "connectGo")
        assert alias is not None  # noqa: S101
        assert go is not None  # noqa: S101
        alias.setText("synthetic-uat")
        go.click()

    def idle() -> bool:
        return not controller.busy

    dialog = dialog_for(uat)
    written.append(_grab(app, dialog, out / f"connect-choose-{name}.png"))
    started, release = threading.Event(), threading.Event()
    original = port.sf.open_sf_cli

    def held(target: str) -> FakeSession:
        started.set()
        release.wait(10)
        return original(target)

    port.sf.open_sf_cli = held  # type: ignore[method-assign]
    asked = ConnectDialog.ask_confirm

    def answer() -> None:
        typed = dialog.findChild(QLineEdit, "orgIdTyped")
        bind = dialog.findChild(QPushButton, "orgBind")
        assert typed is not None  # noqa: S101
        assert bind is not None  # noqa: S101
        typed.setText(ORG_ID)
        written.append(_grab(app, dialog, out / f"connect-confirm-{name}.png"))
        bind.click()

    def confirm(found: OrgIdentity) -> bool:
        QTimer.singleShot(150, answer)
        return asked(dialog, found)

    dialog.ask_confirm = confirm  # type: ignore[method-assign]
    sign_in_with_sf(dialog)
    _until(app, started.is_set)
    written.append(_grab(app, dialog, out / f"connect-verifying-{name}.png"))
    release.set()
    _until(app, idle)
    port.sf.open_sf_cli = original  # type: ignore[method-assign]
    port.sf.error = ConnectedAppBlockedError()
    stopped = dialog_for(port.leaf("QA"))
    sign_in_with_sf(stopped)
    _until(app, idle)
    toggle = stopped.findChild(QPushButton, "detailsToggle")
    assert toggle is not None  # noqa: S101
    toggle.click()
    written.append(_grab(app, stopped, out / f"connect-stopped-{name}.png"))
    stopped.reject()
    port.sf.error = None
    port.refreshed()
    controller.test(uat.id)
    _until(app, idle)
    rebind = RebindDialog(controller, uat.id, f"Acme Synthetic / Acme Core / {uat.alias}")
    qt_theme.apply_to(rebind, skin)
    rebind.set_skin(skin)
    rebind.show()
    written.append(_grab(app, rebind, out / f"rebind-{name}.png"))
    rebind.reject()
    controller.shutdown()
    return written


def render_settings(
    out: Path, skins: tuple[str, ...], sizes: tuple[tuple[int, int], ...] = EXPLORER_SIZES
) -> list[Path]:
    """Write ``settings-<skin>-<width>x<height>.png`` for each skin and size (INT-077)."""
    app = QApplication.instance() or QApplication(["ui-screenshots"])
    written: list[Path] = []
    out.mkdir(parents=True, exist_ok=True)
    install = InstallInfo(
        version="0.4.0.dev1",
        data_folder=Path("/Users/you/Library/Application Support/DataLoaderPP"),
        preferences_file=Path("/Users/you/Library/Preferences/DataLoaderPP/preferences.toml"),
    )
    with (
        tempfile.TemporaryDirectory() as tmp,
        open_fake_services(Path(tmp) / "data", FakeTransport()) as services,
    ):
        client = services.registry.create_client("Acme Synthetic")
        for skin in skins:
            shell = ShellPresenter(
                services.registry,
                services.workspaces,
                services.preferences,
                loaded=services.preferences.load().preferences,
                environ={},
                tables=services.mappings,
            )
            shell.select_client(client.id)
            shell.set_theme(Theme(skin))
            window = MainWindow(shell, install=install)
            window.show()
            window.go("settings")
            for width, height in sizes:
                for _ in range(2):
                    window.resize(width, height)
                    for _ in range(8):
                        app.processEvents()
                target = out / f"settings-{skin}-{width}x{height}.png"
                window.grab().save(str(target))
                written.append(target)
            window.close()
            shell.shutdown()
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True, help="Folder for the PNG files.")
    parser.add_argument("--skins", default=",".join(SKINS), help="Comma-separated skin names.")
    parser.add_argument(
        "--explorer", action="store_true", help="Only the Data Explorer, at each size."
    )
    parser.add_argument("--home", action="store_true", help="Only Home, at each size.")
    parser.add_argument(
        "--environments",
        action="store_true",
        help="Only the Environment Manager page, at each size.",
    )
    parser.add_argument("--prepare", action="store_true", help="Only Prepare, at each size.")
    parser.add_argument(
        "--query", action="store_true", help="Only the SOQL workbench, at each size."
    )
    parser.add_argument(
        "--connect", action="store_true", help="Only the Connect and Rebind dialogs."
    )
    parser.add_argument("--map", action="store_true", help="Only the Map page, at each size.")
    parser.add_argument(
        "--validate", action="store_true", help="Only the Validate page, at each size."
    )
    parser.add_argument("--jobs", action="store_true", help="Only the Jobs page, at each size.")
    parser.add_argument(
        "--advisor", action="store_true", help="Only the Advisor page, at each size."
    )
    parser.add_argument(
        "--quick_load", action="store_true", help="Only the Quick Load page, at each size."
    )
    parser.add_argument(
        "--plan_load", action="store_true", help="Only Load with Plan this load, at each size."
    )
    parser.add_argument(
        "--settings", action="store_true", help="Only the Settings page, at each size."
    )
    parser.add_argument("--mask", action="store_true", help="Only the Mask page (INT-144).")
    parser.add_argument(
        "--sizes",
        default=",".join(f"{w}x{h}" for w, h in EXPLORER_SIZES),
        help=(
            "Comma-separated WIDTHxHEIGHT sizes for --explorer, --home, --environments, "
            "--prepare, --query, --map, --validate, --jobs, --advisor, --quick_load, --plan_load "
            "and --settings."
        ),
    )
    args = parser.parse_args(argv)
    skins = tuple(name for name in args.skins.split(",") if name)
    sizes = tuple(
        (int(w), int(h)) for w, h in (size.split("x") for size in args.sizes.split(",") if size)
    )
    pages = {
        "explorer": render_explorer,
        "home": render_home,
        "environments": render_environments,
        "prepare": render_prepare,
        "query": render_query,
        "map": render_map,
        "validate": render_validate,
        "jobs": render_jobs,
        "advisor": render_advisor,
        "quick_load": render_quick_load,
        "plan_load": render_plan_load,
        "settings": render_settings,
        "mask": render_mask,
    }
    chosen = next((name for name in pages if getattr(args, name)), None)
    if chosen is not None:
        written = pages[chosen](args.out, skins, sizes)
    elif args.connect:
        written = render_connect(args.out, skins)
    else:
        written = render(args.out, skins)
    for path in written:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
