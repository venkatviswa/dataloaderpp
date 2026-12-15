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
import time
from pathlib import Path

from PySide6.QtCore import QItemSelectionModel
from PySide6.QtWidgets import (
    QApplication,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QPushButton,
    QTableView,
    QTableWidget,
    QTableWidgetItem,
    QTreeWidget,
)

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dataloaderpp.core.imports import CsvOptions  # noqa: E402
from dataloaderpp.core.preferences import Theme  # noqa: E402
from dataloaderpp.core.profiling import ProfileOptions  # noqa: E402
from dataloaderpp.ui.data_page import DataPage  # noqa: E402
from dataloaderpp.ui.data_view import DataPresenter  # noqa: E402
from dataloaderpp.ui.prepare_page import PreparePage  # noqa: E402
from dataloaderpp.ui.prepare_view import PreparePresenter  # noqa: E402
from dataloaderpp.ui.presenter import ShellPresenter  # noqa: E402
from dataloaderpp.ui.query_page import QueryPage  # noqa: E402
from dataloaderpp.ui.query_view import QueryPresenter  # noqa: E402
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
            )
            shell.select_client(client.id)
            shell.open_workspace(workspace.id)
            shell.set_theme(Theme(skin))
            presenter = DataPresenter(services.previews, services.profiles)
            window = MainWindow(shell, data=presenter)
            window.show()
            window.go("data")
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
        edit = page.findChild(QLineEdit, f"field_{name}")
        assert edit is not None, name  # noqa: S101 - a script, not a check
        edit.setText(value)
    apply = page.findChild(QPushButton, "applyButton")
    assert apply is not None  # noqa: S101
    apply.click()


def render_prepare(
    out: Path, skins: tuple[str, ...], sizes: tuple[tuple[int, int], ...] = EXPLORER_SIZES
) -> list[Path]:
    """Write ``prepare-<skin>-<width>x<height>.png`` for each skin and size (INT-059): a
    synthetic recipe of five steps with the map step open in the editor."""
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
            _prepare_step(page, "trim", {"columns": "Name"})
            _prepare_step(page, "blank_to_null", {"columns": "BillingState"})
            page.add_step("map_values")
            columns = page.findChild(QLineEdit, "field_columns")
            add = page.findChild(QPushButton, "addMappingButton")
            table = page.findChild(QTableWidget, "field_mapping")
            assert columns is not None  # noqa: S101
            assert add is not None  # noqa: S101
            assert table is not None  # noqa: S101
            columns.setText("BillingState")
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
        "--sizes",
        default=",".join(f"{w}x{h}" for w, h in EXPLORER_SIZES),
        help=(
            "Comma-separated WIDTHxHEIGHT sizes for --explorer, --home, --environments, "
            "--prepare and --query."
        ),
    )
    args = parser.parse_args(argv)
    skins = tuple(name for name in args.skins.split(",") if name)
    sizes = tuple(
        (int(w), int(h)) for w, h in (size.split("x") for size in args.sizes.split(",") if size)
    )
    if args.explorer:
        written = render_explorer(args.out, skins, sizes)
    elif args.home:
        written = render_home(args.out, skins, sizes)
    elif args.environments:
        written = render_environments(args.out, skins, sizes)
    elif args.prepare:
        written = render_prepare(args.out, skins, sizes)
    elif args.query:
        written = render_query(args.out, skins, sizes)
    else:
        written = render(args.out, skins)
    for path in written:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
