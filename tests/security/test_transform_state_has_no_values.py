"""INT-015: cell values, fill values, map entries and patterns never reach state, logs or
error messages (ENC-06)."""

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
from dataloaderpp.core.transforms import Operation, TransformBlockedError
from dataloaderpp.core.workspace import VolumeStatus
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.workspace import STATE_FILE, FileWorkspaceStore
from tests.security._planted import RECORD_VALUES

COLUMN = "CanaryColumnSsn"
FILL = "CanaryFillValue4471"
MAPPED = "CanaryMappedValue8812"
PATTERN = "CanaryPattern[0-9]+"
ADAPTER: TypeAdapter[Operation] = TypeAdapter(Operation)


class _Volume:
    def check(self, folder: Path) -> VolumeStatus:
        return VolumeStatus.ENCRYPTED


def test_transform_state_logs_and_errors_hold_no_planted_value(tmp_path: Path) -> None:
    rows = "\n".join(f'"{value}"' for value in RECORD_VALUES) + "\n"
    source = tmp_path / "canary.csv"
    source.write_text(f"{COLUMN}\n{rows}", encoding="utf-8")
    stream = io.StringIO()
    logger = logging.getLogger("test.security.transforms")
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
        operations = [
            {"op": "fill_null", "columns": [COLUMN], "value": FILL},
            {"op": "map_values", "columns": [COLUMN], "mapping": {RECORD_VALUES[0]: MAPPED}},
            {"op": "regex_replace", "columns": [COLUMN], "pattern": PATTERN, "replace_with": FILL},
            {
                "op": "map_values",
                "columns": [COLUMN],
                "mapping": {RECORD_VALUES[0]: MAPPED},
                "unmapped": "error",
                "on_error": "quarantine",
            },
        ]
        for op in operations:
            service.apply(
                workspace.id, table.id, ADAPTER.validate_python(op), active_client=client.id
            )
        with pytest.raises(TransformBlockedError) as blocked:
            service.apply(
                workspace.id,
                table.id,
                ADAPTER.validate_python({"op": "cast", "columns": [COLUMN], "to": "integer"}),
                active_client=client.id,
            )
        errors.append(str(blocked.value))
    finally:
        store.close()
    with closing(sqlite3.connect(Path(workspace.folder) / STATE_FILE)) as db:
        dump = "\n".join(db.iterdump())
    for planted in (*RECORD_VALUES, COLUMN, FILL, MAPPED, PATTERN):
        assert planted not in dump
        assert planted not in stream.getvalue()
        assert all(planted not in message for message in errors)
