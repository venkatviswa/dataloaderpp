"""INT-011: a profile without include values holds no record value; state and logs never do
(ENC-06, §6)."""

import io
import logging
import sqlite3
from contextlib import closing
from pathlib import Path

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.profiling import ProfileService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.profiling import ProfileOptions
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.workspace import VolumeStatus
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.workspace import STATE_FILE, FileWorkspaceStore
from tests.security._planted import RECORD_VALUES

COLUMN = "CanaryColumnSsn"


class _Volume:
    def check(self, folder: Path) -> VolumeStatus:
        return VolumeStatus.ENCRYPTED


def test_profile_state_and_logs_hold_no_planted_value(tmp_path: Path) -> None:
    rows = "\n".join(f'"{value}"' for value in RECORD_VALUES * 3)
    source = tmp_path / "canary.csv"
    source.write_text(f"{COLUMN}\n{rows}\n", encoding="utf-8")
    stream = io.StringIO()
    logger = logging.getLogger("test.security.profiles")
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
        profiles = ProfileService(workspaces, files, logger=logger)
        hidden = profiles.profile(workspace.id, table.id, ProfileOptions(), active_client=client.id)
        profiles.profile(
            workspace.id, table.id, ProfileOptions(include_values=True), active_client=client.id
        )
        stored = workspaces.read_artifact(workspace.id, hidden.artifact.id, active_client=client.id)
    finally:
        store.close()
    text = stored.decode("utf-8")
    for planted in RECORD_VALUES:
        assert planted not in text
    with closing(sqlite3.connect(Path(workspace.folder) / STATE_FILE)) as db:
        dump = "\n".join(db.iterdump())
    for planted in (*RECORD_VALUES, COLUMN):
        assert planted not in dump
        assert planted not in stream.getvalue()
