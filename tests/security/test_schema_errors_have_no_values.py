"""INT-024: schema errors and the cache folder never carry picklist values or names."""

import json
from pathlib import Path

import pytest

from dataloaderpp.connectors.salesforce.schema import (
    DescribeClient,
    HttpReply,
    parse_object_describe,
    parse_picklist_values,
)
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.schema import SchemaKey, dependent_values
from dataloaderpp.infrastructure.schema_cache import FileSchemaCache
from tests.security._planted import PLANTED, RECORD_VALUES

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "schema"
PARTNER = "012Dn0000000SynAAA"
CANARY_OBJECT = "Acme_Canary_Project__c"


def _with_canaries() -> bytes:
    data = json.loads((FIXTURES / "account.json").read_bytes())
    for index, value in enumerate(RECORD_VALUES):
        data["fields"][4]["picklistValues"][index % 4]["value"] = value
    return json.dumps(data).encode()


@pytest.mark.parametrize("planted", PLANTED)
def test_parse_errors_never_quote_the_body(planted: str) -> None:
    for body in (
        json.dumps({"name": planted}).encode(),
        json.dumps({"name": "Account", "label": planted, "fields": [{"label": planted}]}).encode(),
        planted.encode() + b"{",
    ):
        with pytest.raises(DataLoaderError) as caught:
            parse_object_describe(body)
        assert planted not in str(caught.value)


@pytest.mark.parametrize("status", [400, 401, 403, 404, 500])
def test_http_errors_never_quote_names_or_body(status: int) -> None:
    class Http:
        def get(self, path: str) -> HttpReply:
            return HttpReply(status, json.dumps(list(PLANTED)).encode())

    with pytest.raises(DataLoaderError) as caught:
        DescribeClient(Http(), "62.0").object_describe(CANARY_OBJECT)
    text = str(caught.value)
    assert CANARY_OBJECT not in text
    for planted in PLANTED:
        assert planted not in text


def test_dependent_lookup_errors_never_quote_values() -> None:
    account = parse_object_describe(_with_canaries())
    for value in RECORD_VALUES:
        with pytest.raises(DataLoaderError) as caught:
            dependent_values(account, "Type", value)
        assert value not in str(caught.value)


def test_cache_paths_hold_no_names(tmp_path: Path) -> None:
    key = SchemaKey(environment_id="env_" + "c" * 32, org_id="00D" + "E" * 15, api_version="62.0")
    cache = FileSchemaCache(tmp_path)
    body = (FIXTURES / "picklists-partner.json").read_bytes()
    picklists = parse_picklist_values(body, "Account", PARTNER)
    cache.save(key, f"object/{CANARY_OBJECT.lower()}", "{}")
    cache.save(key, f"picklists/{CANARY_OBJECT.lower()}/{PARTNER}", picklists.model_dump_json())
    for path in tmp_path.rglob("*"):
        assert "canary" not in path.name.lower()
        assert "acme" not in path.name.lower()
