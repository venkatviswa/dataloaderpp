"""INT-007: a workspace state.sqlite never holds a record value or secret (ENC-06, AC-17)."""

import hashlib
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.models import Artifact, Classification, new_id
from dataloaderpp.core.redaction import Redactor
from dataloaderpp.core.workspace import Retention, VolumeStatus
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.workspace import STATE_FILE, FileWorkspaceStore
from tests.security._planted import PATTERN_SECRETS, RECORD_VALUES, REGISTERED_SECRETS

FORBIDDEN_COLUMN = re.compile(
    r"secret|token|password|passwd|credential|payload|record|cookie|session|value|soql|"
    r"query|file_name|filename|original",
    re.IGNORECASE,
)


class _Volume:
    def check(self, folder: Path) -> VolumeStatus:
        return VolumeStatus.ENCRYPTED


def _session(tmp_path: Path) -> list[Path]:
    content = "\n".join((*RECORD_VALUES, *REGISTERED_SECRETS, *PATTERN_SECRETS)).encode()
    store = SqliteRegistry.open(tmp_path / "registry.sqlite")
    folders: list[Path] = []
    try:
        registry = RegistryService(store)
        workspaces = WorkspaceService(store, registry, FileWorkspaceStore(tmp_path), _Volume())
        for name in ("Acme Industrial", "Globex Retail"):
            client = registry.create_client(name)
            for retention in Retention:
                workspace = workspaces.create(
                    client.id, f"{name} {retention.value}", retention=retention
                )
                ws = workspace.workspace
                artifact = Artifact(
                    id=new_id("art"),
                    dataset_id=new_id("ds"),
                    classification=Classification.RAW_RESTRICTED,
                    sha256=hashlib.sha256(content).hexdigest(),
                    schema_hash="0" * 64,
                    row_count=len(RECORD_VALUES),
                    created_at=datetime(2026, 12, 13, tzinfo=UTC),
                )
                workspaces.open(ws.id, active_client=client.id)
                workspaces.add_artifact(ws.id, artifact, content, active_client=client.id)
                workspaces.close(ws.id, active_client=client.id)
                folders.append(Path(ws.folder))
    finally:
        store.close()
    return folders


def test_no_planted_value_in_any_state_file(tmp_path: Path) -> None:
    for folder in _session(tmp_path):
        raw = (folder / STATE_FILE).read_bytes().decode("latin-1")
        for planted in (*RECORD_VALUES, *REGISTERED_SECRETS, *PATTERN_SECRETS):
            assert planted not in raw
        assert Redactor().scrub(raw) == raw
        assert "Acme" not in raw
        assert "Globex" not in raw


def test_no_planted_value_in_the_registry(tmp_path: Path) -> None:
    _session(tmp_path)
    raw = (tmp_path / "registry.sqlite").read_bytes().decode("latin-1")
    for planted in (*RECORD_VALUES, *REGISTERED_SECRETS, *PATTERN_SECRETS):
        assert planted not in raw


def test_no_state_column_is_named_like_a_value(tmp_path: Path) -> None:
    folder = _session(tmp_path)[0]
    with closing(sqlite3.connect(folder / STATE_FILE)) as db:
        tables = [r[0] for r in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")]
        columns = [
            f"{table}.{row[1]}"
            for table in tables
            for row in db.execute(f"PRAGMA table_info({table})")
        ]
    assert tables
    assert [c for c in columns if FORBIDDEN_COLUMN.search(c)] == []
