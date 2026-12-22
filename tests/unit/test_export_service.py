"""INT-019: ExportService writes a table to a file the user chose, with a manifest, a state
record and a log line (PREP-09, SQL-09)."""

import hashlib
import io
import json
import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import TypeAdapter

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.exports import ExportRun, ExportService
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.transforms import TransformService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.bootstrap import export_service
from dataloaderpp.core.exports import (
    ExportExistsError,
    ExportFormat,
    ExportManifest,
    ExportNotATableError,
    ExportWarning,
)
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.models import Classification
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.registry import RegistryArchivedError
from dataloaderpp.core.transforms import Operation
from dataloaderpp.core.workspace import (
    ArtifactIntegrityError,
    VolumeStatus,
    WorkspaceNotFoundError,
    WorkspaceScopeError,
)
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.workspace import FileWorkspaceStore

CSV = b"Id,Audit,Name\n001,a1,Ann\n002,a2,Bob\n"
ADAPTER: TypeAdapter[Operation] = TypeAdapter(Operation)
MARK = ADAPTER.validate_python({"op": "exclude_from_payload", "columns": ["Audit"]})


class Clock:
    def __init__(self) -> None:
        self.moment = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.moment += timedelta(seconds=1)
        return self.moment


class Volume:
    def check(self, folder: Path) -> VolumeStatus:
        return VolumeStatus.ENCRYPTED


class Setup:
    def __init__(self, tmp_path: Path, logger: logging.Logger | None = None) -> None:
        self.registry_store = SqliteRegistry.open(tmp_path / "data" / "registry.sqlite")
        clock = Clock()
        self.registry = RegistryService(self.registry_store, now=clock)
        self.files = FileWorkspaceStore(tmp_path / "data")
        self.workspaces = WorkspaceService(
            self.registry_store, self.registry, self.files, Volume(), now=clock
        )
        self.exports = ExportService(self.workspaces, self.files, now=clock, logger=logger)
        self.client = self.registry.create_client("Acme")
        self.workspace = self.workspaces.create(self.client.id, "Q4").workspace
        source = tmp_path / "accounts.csv"
        source.write_bytes(CSV)
        self.imported = ImportService(self.workspaces, self.files, now=clock).import_csv(
            self.workspace.id, source, CsvOptions(), active_client=self.client.id
        )
        self.marked = (
            TransformService(self.workspaces, self.files, now=clock)
            .apply(self.workspace.id, self.imported.table.id, MARK, active_client=self.client.id)
            .table
        )
        self.out = tmp_path / "exports"
        self.out.mkdir()

    def export(
        self,
        artifact_id: str,
        name: str = "accounts.csv",
        *,
        fmt: ExportFormat = ExportFormat.CSV,
        active_client: str | None = None,
        overwrite: bool = False,
    ) -> ExportRun:
        return self.exports.export(
            self.workspace.id,
            artifact_id,
            str(self.out / name),
            fmt,
            active_client=active_client or self.client.id,
            overwrite=overwrite,
        )


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    s = Setup(tmp_path)
    try:
        yield s
    finally:
        s.registry_store.close()


def test_export_writes_the_file_and_a_manifest(setup: Setup) -> None:
    run = setup.export(setup.marked.id)
    target = setup.out / "accounts.csv"
    assert target.read_bytes() == b"Id,Name\n001,Ann\n002,Bob\n"
    assert run.path == target
    assert run.manifest_path == setup.out / "accounts.csv.manifest.json"
    manifest = ExportManifest.model_validate_json(run.manifest_path.read_text(encoding="utf-8"))
    assert manifest == run.manifest
    assert manifest.artifact_id == setup.marked.id
    assert manifest.artifact_sha256 == setup.marked.sha256
    assert manifest.classification is Classification.DERIVED_RESTRICTED
    assert manifest.format is ExportFormat.CSV
    assert manifest.file_sha256 == hashlib.sha256(target.read_bytes()).hexdigest()
    assert (manifest.rows, manifest.columns, manifest.columns_excluded) == (2, ["Id", "Name"], 1)
    assert run.warnings == (ExportWarning.UNMASKED,)


def test_an_imported_table_exports_with_its_raw_label(setup: Setup) -> None:
    run = setup.export(setup.imported.table.id, "raw.parquet", fmt=ExportFormat.PARQUET)
    assert run.manifest.classification is Classification.RAW_RESTRICTED
    assert run.manifest.columns == ["Id", "Audit", "Name"]


def test_export_is_recorded_without_the_path(setup: Setup) -> None:
    run = setup.export(setup.marked.id)
    (record,) = setup.files.list_exports(setup.workspace.folder)
    assert record.export_id == run.manifest.export_id
    assert record.artifact_id == setup.marked.id
    assert record.file_sha256 == run.manifest.file_sha256
    assert (record.rows, record.column_count, record.columns_excluded) == (2, 2, 1)
    assert str(setup.out) not in record.model_dump_json()


def test_existing_file_refused_unless_overwrite(setup: Setup) -> None:
    setup.export(setup.marked.id)
    with pytest.raises(ExportExistsError):
        setup.export(setup.marked.id)
    setup.export(setup.marked.id, overwrite=True)
    assert len(setup.files.list_exports(setup.workspace.folder)) == 2


def test_source_artifact_refused(setup: Setup) -> None:
    with pytest.raises(ExportNotATableError):
        setup.export(setup.imported.source.id)
    assert list(setup.out.iterdir()) == []


def test_other_client_and_archived_workspace_refused(setup: Setup) -> None:
    other = setup.registry.create_client("Other")
    with pytest.raises((WorkspaceNotFoundError, WorkspaceScopeError)):
        setup.export(setup.marked.id, active_client=other.id)
    setup.workspaces.archive(setup.workspace.id, active_client=setup.client.id)
    with pytest.raises(RegistryArchivedError):
        setup.export(setup.marked.id)
    assert list(setup.out.iterdir()) == []


def test_a_changed_artifact_is_refused(setup: Setup) -> None:
    stored = Path(setup.workspace.folder) / "artifacts" / setup.marked.id
    stored.chmod(0o600)
    stored.write_bytes(b"tampered")
    with pytest.raises(ArtifactIntegrityError):
        setup.export(setup.marked.id)
    assert list(setup.out.iterdir()) == []


def test_log_holds_ids_and_counts_only(tmp_path: Path) -> None:
    stream = io.StringIO()
    logger = logging.getLogger("test.export.service")
    configure_logging(stream, Redactor(), logger=logger)
    setup = Setup(tmp_path, logger=logger)
    try:
        run = setup.export(setup.marked.id)
    finally:
        setup.registry_store.close()
    events = [json.loads(line) for line in stream.getvalue().splitlines()]
    event = next(e for e in events if e["event"] == "export.written")
    assert event["fields"] == {
        "workspace_id": setup.workspace.id,
        "artifact_id": setup.marked.id,
        "export_id": run.manifest.export_id,
        "format": "csv",
        "rows": 2,
        "column_count": 2,
        "columns_excluded": 1,
    }
    assert str(setup.out) not in stream.getvalue()


def test_bootstrap_wiring(tmp_path: Path) -> None:
    with export_service({"DLPP_DATA_DIR": str(tmp_path)}) as service:
        assert isinstance(service, ExportService)


def test_an_existing_manifest_name_is_refused_unless_overwrite(setup: Setup) -> None:
    """Without overwrite, a file already at the manifest's name is kept, and nothing is
    written, the export itself included."""
    first = setup.export(setup.marked.id)
    first.path.unlink()
    kept = first.manifest_path.read_bytes()
    with pytest.raises(ExportExistsError):
        setup.export(setup.marked.id)
    assert first.manifest_path.read_bytes() == kept
    assert not first.path.exists()
