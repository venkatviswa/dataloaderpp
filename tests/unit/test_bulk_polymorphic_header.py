"""INT-116: a lookup by a parent's key on Bulk 2.0, polymorphic fields included (XREF-07).

Salesforce takes ``ObjectType:Relationship.Field`` as the header of a polymorphic lookup
by key; a lookup to one object keeps ``Relationship.Field``. Every value is made up.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from dataloaderpp.connectors.salesforce.schema import parse_object_describe
from dataloaderpp.core.load_settings import LoadSettings, SerializationMappingError
from dataloaderpp.core.mapping import Lookup, Mapping
from dataloaderpp.core.schema import ObjectDescribe
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.parent_keys import reference_header
from dataloaderpp.engines.serialization import bulk_parts, collections_batches

SCHEMA = Path(__file__).resolve().parents[1] / "fixtures" / "schema"


def _describe(name: str) -> ObjectDescribe:
    return parse_object_describe((SCHEMA / f"{name}.json").read_bytes())


CASE = _describe("case")
ACCOUNT = _describe("account")


def _table(tmp_path: Path, data: dict[str, list[Any]]) -> Path:
    rows = len(next(iter(data.values())))
    path = tmp_path / "ready.parquet"
    pl.DataFrame({LINEAGE_COLUMN: list(range(1, rows + 1)), **data}).write_parquet(path)
    return path


def _case_mapping(owner: dict[str, str]) -> Mapping:
    return Mapping.model_validate(
        {
            "mapping_id": "m",
            "object": "Case",
            "operation": "insert",
            "fields": [
                {"target": "Subject", "source": "Subject"},
                {"target": "OwnerId", "source": "Owner", "lookup": owner},
            ],
        }
    )


def test_a_polymorphic_lookup_by_key_writes_its_object_in_the_header(tmp_path: Path) -> None:
    table = _table(tmp_path, {"Subject": ["Hi"], "Owner": ["u@example.invalid"]})
    mapping = _case_mapping({"object": "User", "field": "Username"})
    (part,) = bulk_parts(table, mapping, CASE, LoadSettings())
    header = part.data.decode().splitlines()[0]
    assert header == "Subject,User:Owner.Username"


def test_the_object_must_be_one_the_field_points_at(tmp_path: Path) -> None:
    table = _table(tmp_path, {"Subject": ["Hi"], "Owner": ["x"]})
    mapping = _case_mapping({"object": "Account", "field": "Legacy_Key__c"})
    with pytest.raises(SerializationMappingError):
        bulk_parts(table, mapping, CASE, LoadSettings())
    with pytest.raises(SerializationMappingError):
        collections_batches(table, mapping, CASE, LoadSettings())


def test_a_lookup_to_one_object_keeps_the_plain_header(tmp_path: Path) -> None:
    table = _table(tmp_path, {"Name": ["Northwind"], "Parent Key": ["NW-001"]})
    mapping = Mapping.model_validate(
        {
            "mapping_id": "m",
            "object": "Account",
            "operation": "insert",
            "fields": [
                {"target": "Name", "source": "Name"},
                {
                    "target": "ParentId",
                    "source": "Parent Key",
                    "lookup": {"object": "Account", "field": "Legacy_Key__c"},
                },
            ],
        }
    )
    (part,) = bulk_parts(table, mapping, ACCOUNT, LoadSettings())
    assert part.data.decode().splitlines()[0] == "Name,Parent.Legacy_Key__c"


def test_reference_header_matches_what_bulk_writes() -> None:
    owner = CASE.field("OwnerId")
    parent = ACCOUNT.field("ParentId")
    assert reference_header(owner, Lookup(object="Group", field="DeveloperName")) == (
        "Group:Owner.DeveloperName"
    )
    assert reference_header(parent, Lookup(object="Account", field="Legacy_Key__c")) == (
        "Parent.Legacy_Key__c"
    )


def test_collections_send_the_parent_type_for_a_polymorphic_key(tmp_path: Path) -> None:
    table = _table(tmp_path, {"Subject": ["Hi"], "Owner": ["Support"]})
    mapping = _case_mapping({"object": "Group", "field": "DeveloperName"})
    (batch,) = collections_batches(table, mapping, CASE, LoadSettings())
    assert batch.body is not None
    record = json.loads(batch.body)["records"][0]
    assert record["Owner"] == {"attributes": {"type": "Group"}, "DeveloperName": "Support"}
