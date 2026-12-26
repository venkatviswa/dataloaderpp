"""A workspace with one synthetic Account table, for the Map and Validate tests (INT-031).

Every name, key and value here is made up.
"""

from __future__ import annotations

import io
import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.exports import ExportService
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.mappings import MappingService
from dataloaderpp.application.validation import ValidationService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.connectors.salesforce.schema import parse_object_describe
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.mapping import Mapping
from dataloaderpp.core.schema import ObjectDescribe
from dataloaderpp.core.workspace import VolumeStatus
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.secrets import KeyringWorkspaceKeys
from dataloaderpp.infrastructure.workspace import FileWorkspaceStore

SCHEMA = Path(__file__).resolve().parents[1] / "fixtures" / "schema"

#: Six synthetic accounts. Row 3 has a name longer than 255 characters, rows 4 and 5 share a
#: key, row 6 has a score that is not a number and a blank name.
LONG_NAME = "Northwind " + "x" * 260
CSV = (
    "Legacy Key,Company,Score,Tier,Parent Key,Fax\n"
    "NW-001,Northwind Traders,10,,P-1,\n"
    "NW-002,Contoso Supply,20,,P-2,\n"
    f"NW-003,{LONG_NAME},30,,P-1,\n"
    "NW-004,Fabrikam Goods,40,,P-9,\n"
    "NW-004,Fabrikam Two,50,,,\n"
    "NW-006,,abc,,,\n"
).encode()


def account_describe() -> ObjectDescribe:
    data = json.loads((SCHEMA / "account.json").read_bytes())
    return parse_object_describe(json.dumps(data).encode())


ACCOUNT = account_describe()


class Clock:
    def __init__(self) -> None:
        self.moment = datetime(2026, 12, 15, 10, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.moment += timedelta(seconds=1)
        return self.moment


class MemoryKeys:
    """An in-memory keyring for workspace data keys (INT-147): strict workspaces are sealed."""

    def __init__(self) -> None:
        self.items: dict[tuple[str, str], str] = {}

    def put(self, ref: Any, value: str) -> None:
        self.items[(ref.service, ref.account)] = value

    def get(self, ref: Any) -> str | None:
        return self.items.get((ref.service, ref.account))

    def delete(self, ref: Any) -> bool:
        return self.items.pop((ref.service, ref.account), None) is not None


class Volume:
    def check(self, folder: Path) -> VolumeStatus:
        return VolumeStatus.ENCRYPTED


def upsert_mapping(**extra: Any) -> Mapping:
    data: dict[str, Any] = {
        "mapping_id": "account-upsert",
        "object": "Account",
        "operation": "upsert",
        "external_id_field": "Legacy_Key__c",
        "fields": [
            {"target": "Legacy_Key__c", "source": "Legacy Key"},
            {"target": "Name", "source": "Company"},
            {"target": "Rating_Score__c", "source": "Score"},
        ],
        "excluded_sources": ["Tier", "Parent Key", "Fax"],
    }
    data.update(extra)
    return Mapping.model_validate(data)


class Workbench:
    def __init__(self, tmp_path: Path, logger: logging.Logger | None = None) -> None:
        self.tmp = tmp_path
        self.registry_store = SqliteRegistry.open(tmp_path / "data" / "registry.sqlite")
        clock = Clock()
        self.registry = RegistryService(self.registry_store, now=clock)
        self.files = FileWorkspaceStore(tmp_path / "data", keys=KeyringWorkspaceKeys(MemoryKeys()))
        self.workspaces = WorkspaceService(
            self.registry_store, self.registry, self.files, Volume(), now=clock
        )
        self.imports = ImportService(self.workspaces, self.files, now=clock)
        self.exports = ExportService(self.workspaces, self.files, now=clock)
        self.mappings = MappingService(self.workspaces, self.files, now=clock, logger=logger)
        self.validation = ValidationService(
            self.workspaces, self.files, self.mappings, now=clock, logger=logger
        )
        self.client = self.registry.create_client("Northwind")
        self.workspace = self.workspaces.create(self.client.id, "Accounts").workspace
        source = tmp_path / "accounts.csv"
        source.write_bytes(CSV)
        self.table = self.imports.import_csv(
            self.workspace.id, source, CsvOptions(), active_client=self.client.id
        ).table

    @property
    def ws(self) -> str:
        return self.workspace.id

    @property
    def cid(self) -> str:
        return self.client.id

    def read(self, artifact_id: str) -> pl.DataFrame:
        content = self.workspaces.read_artifact(self.ws, artifact_id, active_client=self.cid)
        return pl.read_parquet(io.BytesIO(content))

    def close(self) -> None:
        self.registry_store.close()
