"""INT-121: a cancelled import writes nothing to the workspace (GUI-01, §3.2).

The window reads a file on a worker and offers Cancel. The parse itself is not streamed, so
the import checks the cancel request at each step (after the copy, after the parse, before
the commit); a cancelled import raises ``ImportCancelledError`` and leaves no artifact, no
import record and no scratch file. Quick offline import archives the workspace it made.
"""

from __future__ import annotations

import io
import os
from collections.abc import Callable, Iterator
from pathlib import Path

import openpyxl
import polars as pl
import pytest

from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.bootstrap import build_cli_services, offline_services
from dataloaderpp.core.imports import CsvOptions, ImportCancelledError, XlsxOptions
from dataloaderpp.ui.home_view import NoOpenWorkspaceError, import_busy_line
from dataloaderpp.ui.presenter import ShellPresenter
from tests.unit.test_import_service import Setup

CSV = b"Id,Name\n001,Ann\n002,Bo\n"


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    s = Setup(tmp_path)
    try:
        yield s
    finally:
        s.registry_store.close()


def _after(calls: int) -> Callable[[], bool]:
    """A cancel request that arrives after ``calls`` checks have passed."""
    seen = [0]

    def cancelled() -> bool:
        seen[0] += 1
        return seen[0] > calls

    return cancelled


def _nothing_stored(setup: Setup) -> None:
    artifacts = setup.workspaces.list_artifacts(setup.workspace.id, active_client=setup.client.id)
    assert artifacts == []
    scratch = Path(setup.workspace.folder) / "tmp"
    assert [p for p in scratch.rglob("*") if p.is_file()] == []


@pytest.mark.parametrize("passed", [0, 1, 2])
def test_a_cancelled_csv_import_stores_nothing(setup: Setup, passed: int) -> None:
    with pytest.raises(ImportCancelledError) as caught:
        setup.imports.import_csv(
            setup.workspace.id,
            setup.source(CSV),
            CsvOptions(),
            active_client=setup.client.id,
            cancel=_after(passed),
        )
    assert caught.value.message == "Import cancelled. Nothing was imported."
    _nothing_stored(setup)


def test_a_cancelled_workbook_import_stores_nothing(setup: Setup) -> None:
    book = openpyxl.Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(["Id", "Name"])
    sheet.append(["001", "Ann"])
    path = setup.tmp / "accounts.xlsx"
    book.save(path)
    with pytest.raises(ImportCancelledError):
        setup.imports.import_xlsx(
            setup.workspace.id,
            path,
            XlsxOptions(),
            active_client=setup.client.id,
            cancel=_after(1),
        )
    _nothing_stored(setup)


def test_a_cancelled_parquet_import_stores_nothing(setup: Setup) -> None:
    buffer = io.BytesIO()
    pl.DataFrame({"Id": ["001"], "Name": ["Ann"]}).write_parquet(buffer)
    path = setup.source(buffer.getvalue(), "accounts.parquet")
    with pytest.raises(ImportCancelledError):
        setup.imports.import_parquet(
            setup.workspace.id, path, active_client=setup.client.id, cancel=_after(1)
        )
    _nothing_stored(setup)


def test_an_import_nobody_cancels_is_stored_as_before(setup: Setup) -> None:
    result = setup.imports.import_csv(
        setup.workspace.id,
        setup.source(CSV),
        CsvOptions(),
        active_client=setup.client.id,
        cancel=lambda: False,
    )
    assert result.rows == 2
    artifacts = setup.workspaces.list_artifacts(setup.workspace.id, active_client=setup.client.id)
    assert len(artifacts) == 2


@pytest.fixture
def shell(tmp_path: Path) -> Iterator[tuple[ShellPresenter, Path, WorkspaceService]]:
    env = {**os.environ, "DLPP_DATA_DIR": str(tmp_path / "data")}
    env.pop("DLPP_APPEARANCE_THEME", None)
    store = build_cli_services(env).preferences
    with offline_services(env) as services:
        acme = services.registry.create_client("Acme Synthetic")
        presenter = ShellPresenter(
            services.registry,
            services.workspaces,
            store,
            loaded=store.load().preferences,
            environ=env,
            imports=services.imports,
        )
        presenter.select_client(acme.id)
        path = tmp_path / "Accounts.csv"
        path.write_bytes(CSV)
        yield presenter, path, services.workspaces
        presenter.shutdown()


def test_a_cancelled_quick_import_leaves_no_workspace(
    shell: tuple[ShellPresenter, Path, WorkspaceService],
) -> None:
    presenter, path, workspaces = shell
    with pytest.raises(ImportCancelledError):
        presenter.read_quick_import(path, cancel=_after(1))
    assert workspaces.list(presenter.active_client) == []
    assert presenter.open_workspace_id is None


def test_quick_import_reads_first_and_opens_after(
    shell: tuple[ShellPresenter, Path, WorkspaceService],
) -> None:
    presenter, path, _ = shell
    read = presenter.read_quick_import(path)
    assert read.rows == 2
    assert presenter.open_workspace_id is None
    result = presenter.finish_quick_import(read)
    assert presenter.open_workspace_id == read.workspace_id == result.row.workspace_id
    assert result.rows == 2


def test_a_cancelled_import_into_a_workspace_adds_no_table(
    shell: tuple[ShellPresenter, Path, WorkspaceService],
) -> None:
    presenter, path, _ = shell
    first = presenter.quick_import(path)
    target = presenter.import_target()
    assert target.workspace_id == first.row.workspace_id
    assert target.name == first.row.name
    with pytest.raises(ImportCancelledError):
        presenter.read_into(target, path, cancel=_after(0))
    assert presenter.details(target.workspace_id).datasets == 2
    assert presenter.read_into(target, path) == 2
    assert presenter.details(target.workspace_id).datasets == 4


def test_the_target_needs_an_open_workspace(
    shell: tuple[ShellPresenter, Path, WorkspaceService],
) -> None:
    presenter, _, _ = shell
    with pytest.raises(NoOpenWorkspaceError):
        presenter.import_target()


def test_the_busy_line_names_the_file_and_its_size() -> None:
    assert import_busy_line("Accounts.csv", 2_400_000) == (
        "Reading Accounts.csv (2.4 MB)… The rest of the window still works."
    )
    assert import_busy_line("tiny.csv", 900) == (
        "Reading tiny.csv (1 KB)… The rest of the window still works."
    )
    assert import_busy_line("Accounts.csv", 2_400_000, cancelling=True) == (
        "Cancelling the import of Accounts.csv. Nothing will be saved."
    )
