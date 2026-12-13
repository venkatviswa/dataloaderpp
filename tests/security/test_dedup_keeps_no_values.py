"""INT-017: duplicate keys, conflicting values and key column names never reach state, logs
or the conflict error (ENC-06)."""

import io
import logging
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from pydantic import TypeAdapter

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.transforms import TransformService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.transforms import Operation, TransformDuplicateConflictError
from dataloaderpp.core.workspace import VolumeStatus
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.workspace import STATE_FILE, FileWorkspaceStore
from tests.security._planted import RECORD_VALUES

KEY = "CanaryKeyColumnEmail"
OTHER = "CanaryOtherColumnName"
ADAPTER: TypeAdapter[Operation] = TypeAdapter(Operation)


class _Volume:
    def check(self, folder: Path) -> VolumeStatus:
        return VolumeStatus.ENCRYPTED


def test_dedup_state_logs_and_errors_hold_no_planted_value(tmp_path: Path) -> None:
    key_a, key_b, value_a, value_b, _ = RECORD_VALUES
    # Two identical rows, then a key shared by two rows that disagree.
    source = tmp_path / "canary.csv"
    source.write_text(
        f"{KEY},{OTHER}\n"
        f'"{key_a}","{value_a}"\n"{key_a}","{value_a}"\n"{key_b}","{value_a}"\n"{key_b}","{value_b}"\n',
        encoding="utf-8",
    )
    stream = io.StringIO()
    logger = logging.getLogger("test.security.dedup")
    configure_logging(stream, Redactor(), logger=logger)
    store = SqliteRegistry.open(tmp_path / "data" / "registry.sqlite")
    errors: list[str] = []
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
        service = TransformService(workspaces, files, logger=logger)
        for strategy in ("quarantine", "keep_survivor"):
            service.apply(
                workspace.id,
                table.id,
                ADAPTER.validate_python(
                    {"op": "deduplicate_exact", "keys": [KEY], "on_conflict": strategy}
                ),
                active_client=client.id,
            )
        with pytest.raises(TransformDuplicateConflictError) as blocked:
            service.apply(
                workspace.id,
                table.id,
                ADAPTER.validate_python({"op": "deduplicate_exact", "keys": [KEY]}),
                active_client=client.id,
            )
        errors.append(str(blocked.value))
    finally:
        store.close()
    assert blocked.value.rows == [3, 4]
    with closing(sqlite3.connect(Path(workspace.folder) / STATE_FILE)) as db:
        dump = "\n".join(db.iterdump())
    for planted in (*RECORD_VALUES, KEY, OTHER):
        assert planted not in dump
        assert planted not in stream.getvalue()
        assert all(planted not in message for message in errors)
