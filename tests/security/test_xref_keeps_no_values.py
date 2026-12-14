"""INT-030: source IDs, keys and usernames never reach the report, files, errors or logs
(XREF-09). Only the restricted translation table holds them."""

import io
import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from dataloaderpp.connectors.salesforce.schema import parse_object_describe
from dataloaderpp.connectors.salesforce.schema.client import HttpReply
from dataloaderpp.connectors.salesforce.xref import SoqlReferenceReader
from dataloaderpp.core.mapping import Mapping
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.xref import (
    DefaultOwnerInvalidError,
    ReferenceQuery,
    XrefOverrideInvalidError,
    XrefQueryError,
    parse_default_owner,
    parse_overrides,
    table_bytes,
)
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.xref import build_for_table, resolve_default_owner, translate
from tests.security._planted import PLANTED

CONTEXT: dict[str, Any] = {
    "source_binding_id": "bind_" + "1" * 32,
    "target_binding_id": "bind_" + "2" * 32,
    "target_org_id": "00DDn0000000TgtAAA",
    "built_at": datetime(2026, 12, 14, 17, 0, tzinfo=UTC),
}
SOURCE_IDS = [f"005Dn0000{n:05d}SrcA" for n in range(len(PLANTED))]
KEYS = [f"{value}@planted.example" for value in PLANTED]


class Org:
    """Source org: every planted user exists. Target org: one inactive match for the first,
    nothing for the rest."""

    def __init__(self, records: list[dict[str, Any]]) -> None:
        self.records = records

    def read(self, query: ReferenceQuery) -> list[dict[str, str | bool | None]]:
        wanted = {value.lower() for value in query.values}
        key = query.key_field or "Id"
        return [
            {name: record.get(name) for name in query.fields}
            for record in self.records
            if str(record.get(key, "")).lower() in wanted
        ]


SOURCE = Org(
    [
        {"Id": rid, "Username": key, "IsActive": True}
        for rid, key in zip(SOURCE_IDS, KEYS, strict=True)
    ]
)
TARGET = Org([{"Id": "005Dn0000000TgtAAA", "Username": KEYS[0], "IsActive": False}])

ACCOUNT = parse_object_describe(
    json.dumps(
        {
            "name": "Work__c",
            "label": "Work",
            "keyPrefix": "a01",
            "fields": [
                {"name": "Id", "label": "Id", "type": "id", "length": 18},
                {
                    "name": "OwnerId",
                    "label": "Owner",
                    "type": "reference",
                    "referenceTo": ["User"],
                    "length": 18,
                    "createable": True,
                    "updateable": True,
                },
            ],
        }
    ).encode()
)
MAPPING = Mapping.model_validate(
    {
        "mapping_id": "m",
        "object": "Work__c",
        "operation": "insert",
        "fields": [{"target": "OwnerId", "source": "Owner"}],
    }
)


def test_planted_keys_and_source_ids_stay_in_the_table(tmp_path: Path) -> None:
    table = tmp_path / "table.parquet"
    rows = len(PLANTED)
    pl.DataFrame({LINEAGE_COLUMN: list(range(1, rows + 1)), "Owner": SOURCE_IDS}).write_parquet(
        table
    )
    stream = io.StringIO()
    root = logging.getLogger("dataloaderpp")
    handler = configure_logging(stream, Redactor(), logger=root, level=logging.DEBUG)
    try:
        outcome = build_for_table(table, MAPPING, ACCOUNT, SOURCE, TARGET, **CONTEXT)
        report = translate(
            table,
            MAPPING,
            ACCOUNT,
            outcome.tables,
            default_owner_id=None,
            diagnostics=tmp_path / "diagnostics.parquet",
            translated=tmp_path / "translated.parquet",
        )
    finally:
        root.removeHandler(handler)
    assert report.rows_blocked == rows
    stored = table_bytes(next(iter(outcome.tables.values()))).decode()
    assert KEYS[0] in stored, "the restricted table holds the keys"
    text = report.model_dump_json() + stream.getvalue()
    text += pl.read_parquet(tmp_path / "diagnostics.parquet").write_csv()
    text += pl.read_parquet(tmp_path / "translated.parquet").write_csv()
    for value in [*PLANTED, *SOURCE_IDS]:
        assert value not in text


def test_errors_hold_no_keys(tmp_path: Path) -> None:
    overrides = parse_overrides(
        json.dumps(
            {
                "version": 1,
                "overrides": [
                    {"reference_type": "user", "source_key": KEYS[1], "target_key": KEYS[0]}
                ],
            }
        )
    )
    table = tmp_path / "table.parquet"
    pl.DataFrame({LINEAGE_COLUMN: [1], "Owner": [SOURCE_IDS[1]]}).write_parquet(table)
    with pytest.raises(XrefOverrideInvalidError) as override:
        build_for_table(table, MAPPING, ACCOUNT, SOURCE, TARGET, overrides=overrides, **CONTEXT)
    with pytest.raises(DefaultOwnerInvalidError) as default:
        resolve_default_owner(parse_default_owner(f"user:{KEYS[0]}"), TARGET)

    class Fails:
        def get(self, path: str) -> HttpReply:
            return HttpReply(500, json.dumps([{"message": KEYS[0]}]).encode())

    reader = SoqlReferenceReader(Fails(), "62.0")
    with pytest.raises(XrefQueryError) as connector:
        reader.read(
            ReferenceQuery(
                object_name="User",
                fields=("Id", "Username"),
                key_field="Username",
                values=(KEYS[0],),
            )
        )
    for caught in (override, default, connector):
        message = str(caught.value)
        for value in [*PLANTED, *KEYS, *SOURCE_IDS]:
            assert value not in message
