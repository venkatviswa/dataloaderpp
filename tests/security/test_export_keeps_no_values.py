"""INT-019: record values and the export path never reach state, the manifest or the log;
a column marked ``exclude_from_payload`` never reaches the exported file (ENC-06, §7.2)."""

import io
import logging
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from pydantic import TypeAdapter

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.exports import ExportService
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.transforms import TransformService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.exports import ExportFormat
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.transforms import Operation
from dataloaderpp.core.workspace import VolumeStatus
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.workspace import STATE_FILE, FileWorkspaceStore
from tests.security._planted import RECORD_VALUES

ADAPTER: TypeAdapter[Operation] = TypeAdapter(Operation)
FOLDER = "CanaryClientFolderName"


class _Volume:
    def check(self, folder: Path) -> VolumeStatus:
        return VolumeStatus.ENCRYPTED


@pytest.mark.parametrize("fmt", list(ExportFormat))
def test_export_keeps_values_and_path_out_of_state_manifest_and_log(
    tmp_path: Path, fmt: ExportFormat
) -> None:
    kept, hidden, *_ = RECORD_VALUES
    source = tmp_path / "canary.csv"
    source.write_text(f'Kept,Hidden\n"{kept}","{hidden}"\n', encoding="utf-8")
    stream = io.StringIO()
    logger = logging.getLogger(f"test.security.export.{fmt.value}")
    configure_logging(stream, Redactor(), logger=logger)
    store = SqliteRegistry.open(tmp_path / "data" / "registry.sqlite")
    try:
        registry = RegistryService(store)
        files = FileWorkspaceStore(tmp_path / "data")
        workspaces = WorkspaceService(store, registry, files, _Volume(), logger=logger)
        client = registry.create_client("Acme")
        workspace = workspaces.create(client.id, "Q4").workspace
        table = (
            ImportService(workspaces, files, logger=logger)
            .import_csv(workspace.id, source, CsvOptions(), active_client=client.id)
            .table
        )
        mark = ADAPTER.validate_python({"op": "exclude_from_payload", "columns": ["Hidden"]})
        marked = (
            TransformService(workspaces, files, logger=logger)
            .apply(workspace.id, table.id, mark, active_client=client.id)
            .table
        )
        out = tmp_path / FOLDER
        out.mkdir()
        run = ExportService(workspaces, files, logger=logger).export(
            workspace.id, marked.id, str(out / f"canary.{fmt.value}"), fmt, active_client=client.id
        )
    finally:
        store.close()
    exported = run.path.read_bytes()
    assert hidden.encode("utf-8") not in exported
    if fmt is ExportFormat.CSV:
        assert kept.encode("utf-8") in exported
    manifest = run.manifest_path.read_text(encoding="utf-8")
    with closing(sqlite3.connect(Path(workspace.folder) / STATE_FILE)) as db:
        state = "\n".join(str(row) for row in db.execute("SELECT * FROM exports"))
    for text in (manifest, state, stream.getvalue()):
        for value in RECORD_VALUES:
            assert value not in text
    for text in (state, stream.getvalue()):
        assert FOLDER not in text
