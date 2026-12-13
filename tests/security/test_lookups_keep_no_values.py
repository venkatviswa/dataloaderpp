"""INT-028: lookup values never reach the report, files, errors or logs."""

import io
import json
import logging
from collections.abc import Sequence
from pathlib import Path

import polars as pl
import pytest

from dataloaderpp.connectors.salesforce.lookups import SoqlRecordFinder
from dataloaderpp.connectors.salesforce.schema import parse_object_describe
from dataloaderpp.connectors.salesforce.schema.client import HttpReply
from dataloaderpp.core.lookups import LookupQueryError
from dataloaderpp.core.mapping import Mapping
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.lookups import check_lookups
from tests.security._planted import PLANTED

SCHEMA = Path(__file__).resolve().parents[1] / "fixtures" / "schema"


class EmptyOrg:
    """Finds nothing, so every planted key is reported as not found."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def find(
        self, object_name: str, key_field: str, values: Sequence[str]
    ) -> list[tuple[str, str]]:
        self.asked += list(values)
        return []


def test_planted_values_stay_in_the_table(tmp_path: Path) -> None:
    account = parse_object_describe((SCHEMA / "account.json").read_bytes())
    rows = len(PLANTED)
    table = tmp_path / "table.parquet"
    pl.DataFrame(
        {LINEAGE_COLUMN: list(range(1, rows + 1)), "Parent": list(PLANTED), "Owner": list(PLANTED)}
    ).write_parquet(table)
    mapping = Mapping.model_validate(
        {
            "mapping_id": "m",
            "object": "Account",
            "operation": "insert",
            "fields": [
                {
                    "target": "ParentId",
                    "source": "Parent",
                    "lookup": {"object": "Account", "field": "Legacy_Key__c"},
                },
                {"target": "OwnerId", "source": "Owner"},
                {"target": "Name", "constant": PLANTED[0]},
            ],
        }
    )
    org = EmptyOrg()
    stream = io.StringIO()
    root = logging.getLogger("dataloaderpp")
    handler = configure_logging(stream, Redactor(), logger=root, level=logging.DEBUG)
    try:
        report = check_lookups(
            table,
            mapping,
            account,
            {"Account": account},
            org,
            diagnostics=tmp_path / "diagnostics.parquet",
            resolved=tmp_path / "resolved.parquet",
        )
    finally:
        root.removeHandler(handler)
    assert report.rows_blocked == rows
    assert org.asked, "the planted keys were looked up"
    text = report.model_dump_json() + stream.getvalue()
    text += pl.read_parquet(tmp_path / "diagnostics.parquet").write_csv()
    text += pl.read_parquet(tmp_path / "resolved.parquet").write_csv()
    for value in PLANTED:
        assert value not in text


def test_connector_errors_hold_no_values(tmp_path: Path) -> None:
    class Fails:
        def get(self, path: str) -> HttpReply:
            return HttpReply(500, json.dumps([{"message": PLANTED[0]}]).encode())

    finder = SoqlRecordFinder(Fails(), "62.0")
    for value in PLANTED:
        with pytest.raises(LookupQueryError) as caught:
            finder.find("Account", "Legacy_Key__c", [value])
        assert value not in str(caught.value)
        assert PLANTED[0] not in str(caught.value)
