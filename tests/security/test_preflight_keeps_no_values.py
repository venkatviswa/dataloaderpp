"""INT-027: values read by the preflight never reach its report, files, errors or logs."""

import io
import json
import logging
from pathlib import Path

import polars as pl

from dataloaderpp.connectors.salesforce.schema import parse_object_describe
from dataloaderpp.core.mapping import Mapping
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.preflight import run_preflight
from tests.security._planted import PLANTED

SCHEMA = Path(__file__).resolve().parents[1] / "fixtures" / "schema"


def test_planted_values_stay_in_the_table(tmp_path: Path) -> None:
    data = json.loads((SCHEMA / "account.json").read_bytes())
    for field in data["fields"]:
        if field["name"] == "Type":
            field["restrictedPicklist"] = True
    describe = parse_object_describe(json.dumps(data).encode())
    rows = len(PLANTED)
    table = tmp_path / "table.parquet"
    pl.DataFrame(
        {
            LINEAGE_COLUMN: list(range(1, rows + 1)),
            "Name": list(PLANTED),
            "Type": list(PLANTED),
            "Legacy_Key__c": [value * 3 for value in PLANTED],
            "AnnualRevenue": list(PLANTED),
            "Active__c": list(PLANTED),
            "RecordTypeId": list(PLANTED),
        }
    ).write_parquet(table)
    fields = [
        {"target": name, "source": name}
        for name in ("Name", "Type", "Legacy_Key__c", "AnnualRevenue", "Active__c", "RecordTypeId")
    ]
    fields.append({"target": "Sub_Type__c", "constant": PLANTED[0]})
    mapping = Mapping.model_validate(
        {"mapping_id": "m", "object": "Account", "operation": "insert", "fields": fields}
    )
    stream = io.StringIO()
    root = logging.getLogger("dataloaderpp")
    handler = configure_logging(stream, Redactor(), logger=root, level=logging.DEBUG)
    try:
        report = run_preflight(
            table,
            mapping,
            describe,
            diagnostics=tmp_path / "diagnostics.parquet",
            ready=tmp_path / "ready.parquet",
        )
    finally:
        root.removeHandler(handler)
    assert report.rows_blocked == rows
    text = report.model_dump_json() + stream.getvalue()
    text += pl.read_parquet(tmp_path / "diagnostics.parquet").write_csv()
    for value in PLANTED:
        assert value not in text
