"""INT-006: registry.sqlite never holds a secret, token or record payload (STO-01, ENC-06)."""

import re
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.core.errors import ContractError
from dataloaderpp.core.redaction import Redactor
from dataloaderpp.core.registry import ExpectedType, RecentKind
from dataloaderpp.infrastructure.registry import SqliteRegistry
from tests.security._planted import PATTERN_SECRETS, REGISTERED_SECRETS

FORBIDDEN_COLUMN = re.compile(
    r"secret|token|password|passwd|credential|refresh|access_?token|payload|record|cookie|"
    r"session|value|key_material",
    re.IGNORECASE,
)


def _two_client_session(path: Path) -> None:
    store = SqliteRegistry.open(path)
    try:
        service = RegistryService(store)
        for name in ("Acme Industrial", "Globex Retail"):
            client = service.create_client(name)
            family = service.create_family(client.id, "Core CRM")
            service.create_environment(family.id, "Prod", ExpectedType.PRODUCTION)
            uat = service.create_environment(family.id, "UAT", ExpectedType.SANDBOX)
            service.rename_environment(uat.id, "UAT 2")
            service.record_recent(client.id, RecentKind.WORKSPACE, ref_id="ws_" + "a" * 32)
            for secret in (REGISTERED_SECRETS[0], *PATTERN_SECRETS):
                with pytest.raises(ContractError):
                    service.create_client(f"X {secret}"[:80])
            service.archive_environment(uat.id)
        service.record_recent(None, RecentKind.SOURCE_FILE, source_path="/data/import.csv")
    finally:
        store.close()


def test_no_secret_or_pattern_in_the_file(tmp_path: Path) -> None:
    path = tmp_path / "registry.sqlite"
    _two_client_session(path)
    raw = path.read_bytes().decode("latin-1")
    for secret in (*REGISTERED_SECRETS, *PATTERN_SECRETS):
        assert secret not in raw
    assert Redactor().scrub(raw) == raw
    assert sorted(p.name for p in tmp_path.iterdir()) == ["registry.sqlite"]


def test_no_column_is_named_like_a_secret_or_a_value(tmp_path: Path) -> None:
    path = tmp_path / "registry.sqlite"
    _two_client_session(path)
    with closing(sqlite3.connect(path)) as db:
        tables = [row[0] for row in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")]
        columns = [
            f"{table}.{row[1]}"
            for table in tables
            for row in db.execute(f"PRAGMA table_info({table})")
        ]
    assert tables
    assert [column for column in columns if FORBIDDEN_COLUMN.search(column)] == []
