"""INT-026: constants in a mapping never reach errors, findings or log lines."""

import io
import json
import logging
from pathlib import Path

import pytest

from dataloaderpp.connectors.salesforce.schema import parse_object_describe
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.mapping import parse_mapping
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.engines.mapping import check_mapping
from tests.security._planted import PLANTED, RECORD_VALUES

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def _with_constant(value: str, **change: object) -> bytes:
    data = json.loads((FIXTURES / "mapping" / "account-insert.json").read_bytes())
    data["fields"][1]["constant"] = value
    return json.dumps(data | change).encode()


@pytest.mark.parametrize("planted", PLANTED)
def test_contract_errors_never_quote_a_constant(planted: str) -> None:
    for raw in (
        _with_constant(planted, operation="nope"),
        _with_constant(planted, surprise=planted),
        _with_constant(planted, mapping_id=planted),
    ):
        with pytest.raises(DataLoaderError) as caught:
            parse_mapping(raw)
        assert planted not in str(caught.value)


def test_findings_and_logs_never_hold_constants() -> None:
    describe = parse_object_describe((FIXTURES / "schema" / "account.json").read_bytes())
    stream = io.StringIO()
    root = logging.getLogger("dataloaderpp")
    handler = configure_logging(stream, Redactor(), logger=root, level=logging.DEBUG)
    try:
        for value in RECORD_VALUES:
            data = json.loads(_with_constant(value, operation="delete"))
            data["fields"].append({"target": "Id", "constant": value})
            report = check_mapping(parse_mapping(json.dumps(data).encode()), describe, ["Company"])
            text = report.model_dump_json()
            assert value not in text
    finally:
        root.removeHandler(handler)
    for value in RECORD_VALUES:
        assert value not in stream.getvalue()
