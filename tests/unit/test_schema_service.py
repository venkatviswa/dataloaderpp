"""INT-024: the schema service reads through its cache and refreshes on request."""

import functools
import io
import json
import logging
from pathlib import Path

import pytest

from dataloaderpp.application.schema import SchemaService
from dataloaderpp.connectors.salesforce.schema import (
    parse_global_describe,
    parse_object_describe,
    parse_picklist_values,
)
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.schema import (
    GlobalDescribe,
    ObjectDescribe,
    RecordTypeNotFoundError,
    RecordTypePicklists,
    SchemaKey,
    SchemaObjectNotFoundError,
    UnsupportedApiVersionError,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "schema"
PARTNER = "012Dn0000000SynAAA"


@functools.cache
def _key() -> SchemaKey:
    return SchemaKey(environment_id="env_" + "b" * 32, org_id="00D" + "B" * 15, api_version="62.0")


class FakeSource:
    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []

    def global_describe(self) -> GlobalDescribe:
        self.calls.append(("global",))
        return parse_global_describe((FIXTURES / "global.json").read_bytes())

    def object_describe(self, object_name: str) -> ObjectDescribe:
        self.calls.append(("object", object_name))
        files = {"account": "account.json", "case": "case.json"}
        name = files.get(object_name.lower())
        if name is None:
            raise SchemaObjectNotFoundError("That object is not in this org.")
        return parse_object_describe((FIXTURES / name).read_bytes())

    def record_type_picklists(self, object_name: str, record_type_id: str) -> RecordTypePicklists:
        self.calls.append(("picklists", object_name, record_type_id))
        body = (FIXTURES / "picklists-partner.json").read_bytes()
        return parse_picklist_values(body, object_name, record_type_id)


class MemoryCache:
    def __init__(self) -> None:
        self.entries: dict[tuple[SchemaKey, str], str] = {}

    def load(self, key: SchemaKey, entry: str) -> str | None:
        return self.entries.get((key, entry))

    def save(self, key: SchemaKey, entry: str, payload: str) -> None:
        self.entries[(key, entry)] = payload

    def clear(self, key: SchemaKey) -> int:
        doomed = [k for k in self.entries if k[0] == key]
        for k in doomed:
            del self.entries[k]
        return len(doomed)


@pytest.fixture
def source() -> FakeSource:
    return FakeSource()


@pytest.fixture
def cache() -> MemoryCache:
    return MemoryCache()


@pytest.fixture
def service(source: FakeSource, cache: MemoryCache) -> SchemaService:
    return SchemaService(source, cache, _key())


def test_objects_are_fetched_once_then_cached(service: SchemaService, source: FakeSource) -> None:
    first = service.objects()
    second = service.objects()
    assert first == second
    assert source.calls == [("global",)]


def test_refresh_fetches_again(service: SchemaService, source: FakeSource) -> None:
    service.objects()
    service.objects(refresh=True)
    assert source.calls == [("global",), ("global",)]


def test_describe_is_cached_by_object(service: SchemaService, source: FakeSource) -> None:
    service.describe("Account")
    service.describe("Account")
    service.describe("Case")
    assert source.calls == [("object", "Account"), ("object", "Case")]


def test_describe_cache_entry_ignores_name_case(service: SchemaService, source: FakeSource) -> None:
    service.describe("Account")
    service.describe("account")
    assert len(source.calls) == 1


def test_cache_entries_are_named_as_documented(service: SchemaService, cache: MemoryCache) -> None:
    service.objects()
    service.describe("Account")
    service.picklists("Account", PARTNER)
    assert {entry for _, entry in cache.entries} == {
        "global",
        "object/account",
        f"picklists/account/{PARTNER}",
    }


def test_damaged_cache_entry_is_fetched_again(
    service: SchemaService, source: FakeSource, cache: MemoryCache
) -> None:
    service.describe("Account")
    cache.entries[(_key(), "object/account")] = '{"name": "Account", "broken": '
    assert service.describe("Account").name == "Account"
    assert source.calls == [("object", "Account"), ("object", "Account")]
    assert json.loads(cache.entries[(_key(), "object/account")])["name"] == "Account"


def test_cache_entry_for_another_object_is_not_trusted(
    service: SchemaService, source: FakeSource, cache: MemoryCache
) -> None:
    case_text = parse_object_describe((FIXTURES / "case.json").read_bytes()).model_dump_json()
    cache.entries[(_key(), "object/account")] = case_text
    assert service.describe("Account").name == "Account"
    assert source.calls == [("object", "Account")]


def test_picklists_need_a_known_record_type(service: SchemaService, source: FakeSource) -> None:
    with pytest.raises(RecordTypeNotFoundError):
        service.picklists("Account", "012Dn0000000ZzzAAA")
    assert ("picklists", "Account", "012Dn0000000ZzzAAA") not in source.calls


def test_picklists_for_an_inactive_record_type_are_refused(service: SchemaService) -> None:
    with pytest.raises(RecordTypeNotFoundError):
        service.picklists("Account", "012Dn0000000OldAAA")


def test_dependent_values_with_and_without_record_type(service: SchemaService) -> None:
    assert service.dependent_values("Account", "Sub_Type__c", "Customer") == ("Direct", "Any")
    assert (
        service.dependent_values("Account", "Sub_Type__c", "Customer", record_type_id=PARTNER) == ()
    )
    assert service.dependent_values(
        "Account", "Sub_Type__c", "Partner", record_type_id=PARTNER
    ) == (
        "Reseller",
        "Any",
    )


def test_unknown_metadata_through_the_service(service: SchemaService) -> None:
    codes = {w.code for w in service.unknown_metadata("Account")}
    assert codes == {"access_unknown", "type_unknown"}


def test_clear_cache_counts_entries(service: SchemaService, cache: MemoryCache) -> None:
    service.objects()
    service.describe("Account")
    assert service.clear_cache() == 2
    assert cache.entries == {}


def test_service_refuses_versions_below_minimum(source: FakeSource, cache: MemoryCache) -> None:
    old = SchemaKey(environment_id=_key().environment_id, org_id=_key().org_id, api_version="59.0")
    with pytest.raises(UnsupportedApiVersionError):
        SchemaService(source, cache, old)


def test_missing_object_is_passed_on(service: SchemaService, cache: MemoryCache) -> None:
    with pytest.raises(SchemaObjectNotFoundError):
        service.describe("Nope__c")
    assert cache.entries == {}


def test_logs_carry_counts_not_names(service: SchemaService) -> None:
    stream = io.StringIO()
    logger = logging.getLogger("dataloaderpp.schema")
    handler = configure_logging(stream, Redactor(), logger=logger)
    try:
        service.objects()
        service.describe("Account")
        service.picklists("Account", PARTNER)
    finally:
        logger.removeHandler(handler)
    text = stream.getvalue()
    assert text
    for name in ("Synthetic_Widget__c", "Customer", "Reseller", "Sub_Type__c", "Legacy_Key__c"):
        assert name not in text
    lines = [json.loads(line) for line in text.splitlines()]
    assert {line["event"] for line in lines} >= {"schema.objects", "schema.describe"}
    assert all("api_version" in line["fields"] for line in lines)
