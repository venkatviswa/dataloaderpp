"""The desktop entry point (INT-012): `dataloaderpp-gui`.

Builds the services through the composition root, loads `preferences.toml` (saying so if
the file was set aside), applies the skin and opens the shell. `--smoke` opens the window,
lets it draw and closes it, for the packaged smoke test (GUI-07).
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from importlib.metadata import PackageNotFoundError, version

from PySide6.QtWidgets import QApplication

from dataloaderpp.application.soql import SoqlWorkbench
from dataloaderpp.bootstrap import (
    OfflineServices,
    build_cli_services,
    offline_services,
    open_connected_reads,
)
from dataloaderpp.ui.data_view import DataPresenter
from dataloaderpp.ui.environments import EnvironmentPresenter
from dataloaderpp.ui.prepare_view import PreparePresenter
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.query_view import QueryPresenter, QuerySession
from dataloaderpp.ui.shell import MainWindow

#: The notice from the last start, if the preferences file had to be set aside.
LAST_NOTICE: str | None = None


def _version() -> str:
    try:
        return version("dataloaderpp")
    except PackageNotFoundError:
        return "unknown"


def query_connector(
    environ: Mapping[str, str], services: OfflineServices
) -> Callable[[str], QuerySession]:
    """The Query page's port (INT-025): the environment's saved sign-in (from
    ``dlpp login``), checked against its binding, over a read-only SOQL workbench."""

    def connect(environment_id: str) -> QuerySession:
        reads = open_connected_reads(environ, environment_id)
        org_id = reads.identity.org_id
        bench = SoqlWorkbench(
            reads.soql,
            services.workspaces,
            services.imports,
            services.exports,
            org_id=org_id,
            api_version=reads.binding.api_version,
        )
        return QuerySession(workbench=bench, schema=reads.schema, org_id=org_id)

    return connect


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="dataloaderpp-gui", add_help=True)
    parser.add_argument("--smoke", action="store_true", help="Open, draw and close.")
    parser.add_argument("--version", action="version", version=_version())
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    global LAST_NOTICE
    try:
        args = _parser().parse_args(list(sys.argv[1:] if argv is None else argv))
    except SystemExit as stop:
        return int(stop.code or 0)
    app = QApplication.instance() or QApplication(["dataloaderpp-gui"])
    assert isinstance(app, QApplication)  # noqa: S101 - widgets need a QApplication
    environ = dict(os.environ)
    store = build_cli_services(environ).preferences
    loaded = store.load()
    LAST_NOTICE = loaded.notice
    font = app.font()
    if font.pointSizeF() > 0:
        font.setPointSizeF(font.pointSizeF() * loaded.preferences.appearance.font_scale)
    # The application font, set before the window, so the stylesheet's headings follow it.
    app.setFont(font)
    with offline_services(environ) as services:
        registry = services.registry
        presenter = ShellPresenter(
            registry, services.workspaces, store, loaded=loaded.preferences, environ=environ
        )
        clients = presenter.clients()
        presenter.select_client(clients[0].client_id)
        window = MainWindow(
            presenter,
            EnvironmentPresenter(registry),
            data=DataPresenter(services.previews, services.profiles),
            prepare=PreparePresenter(services.previews, services.recipes),
            query=QueryPresenter(query_connector(environ, services)),
        )
        window.refresh()
        if loaded.notice:
            window.statusBar().showMessage(loaded.notice)
        window.show()
        if args.smoke:
            app.processEvents()
            window.close()
            return 0
        return app.exec()
