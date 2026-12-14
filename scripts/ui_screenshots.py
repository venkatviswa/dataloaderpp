"""Render Home, Data and Prepare in each skin at 1,440 by 900 over synthetic data (INT-054).

For evidence and hand checks, not a gate: fonts differ per machine, so the pictures are
looked at, not compared. Run from the repository root:

    QT_QPA_PLATFORM=offscreen uv run python scripts/ui_screenshots.py --out shots

The data is made up (a Northwind-style accounts table) in a throwaway data folder; nothing
of the user's is read or written.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dataloaderpp.core.imports import CsvOptions  # noqa: E402
from dataloaderpp.core.preferences import Theme  # noqa: E402
from dataloaderpp.ui.data_view import DataPresenter  # noqa: E402
from dataloaderpp.ui.prepare_page import PreparePage  # noqa: E402
from dataloaderpp.ui.prepare_view import PreparePresenter  # noqa: E402
from dataloaderpp.ui.presenter import ShellPresenter  # noqa: E402
from dataloaderpp.ui.shell import MainWindow  # noqa: E402
from tests.gui.harness.services import open_fake_services  # noqa: E402
from tests.gui.harness.transport import FakeTransport  # noqa: E402

PAGES = ("home", "data", "prepare")
SKINS = ("standard", "dark", "high_contrast", "glass")
STATES = ("VA", "va", "Virginia", "MD", "Delware")
SIZE = (1440, 900)


def _csv() -> bytes:
    rows = [
        f"NW-{i},Account number {i} Holdings,{STATES[i % 5]},{i * 1000},"
        f"A long description for account {i} that runs past the column width"
        for i in range(1, 60)
    ]
    return ("Legacy_Id,Name,BillingState,AnnualRevenue,Description\n" + "\n".join(rows)).encode()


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True, help="Folder for the PNG files.")
    parser.add_argument("--skins", default=",".join(SKINS), help="Comma-separated skin names.")
    args = parser.parse_args(argv)
    skins = tuple(name for name in args.skins.split(",") if name)
    for path in render(args.out, skins):
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
