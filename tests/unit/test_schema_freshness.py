"""INT-032: cached metadata knows its age, is revalidated cheaply and is cleared on a new identity."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from dataloaderpp.application.schema import PullOutcome, SchemaService
from dataloaderpp.connectors.salesforce.schema import parse_object_describe
from dataloaderpp.core.bindings import canonical_user_id
from dataloaderpp.core.schema import ObjectDescribe, SchemaKey
from dataloaderpp.infrastructure.schema_cache import FileSchemaCache
from tests.unit.test_schema_service import FakeSource, MemoryCache

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "schema"
ENV = "env_" + "c" * 32
ORG = "00D" + "C" * 15
USER = canonical_user_id("005" + "C" * 12)
START = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now


class ConditionalSource(FakeSource):
    """A source that can answer "not modified"."""

    def __init__(self) -> None:
        super().__init__()
        self.changed = False

    def object_describe_since(self, object_name: str, since: datetime) -> ObjectDescribe | None:
        self.calls.append(("since", object_name, since.isoformat()))
        if not self.changed:
            return None
        return parse_object_describe((FIXTURES / "account.json").read_bytes())


def _key(*, user: str | None = USER, org: str = ORG, version: str = "62.0") -> SchemaKey:
    return SchemaKey(environment_id=ENV, org_id=org, api_version=version, user_id=user)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def cache(tmp_path: Path) -> FileSchemaCache:
    return FileSchemaCache(tmp_path / "schema")


def _service(
    source: FakeSource, cache: FileSchemaCache, clock: Clock, key: SchemaKey | None = None
) -> SchemaService:
    return SchemaService(source, cache, key or _key(), clock=clock)


def test_age_of_a_cached_object(cache: FileSchemaCache, clock: Clock) -> None:
    service = _service(ConditionalSource(), cache, clock)
    assert service.age("Account") is None
    service.describe("Account")
    cache.touch(_key(), "object/account", START)
    clock.now = START + timedelta(days=3)
    assert service.age("Account") == timedelta(days=3)
    assert service.age("account") == timedelta(days=3)


def test_pull_fetches_then_confirms_unchanged_with_one_conditional_call(
    cache: FileSchemaCache, clock: Clock
) -> None:
    source = ConditionalSource()
    service = _service(source, cache, clock)
    first = service.pull(["Account"])
    assert [(p.name, p.outcome) for p in first] == [("Account", PullOutcome.FETCHED)]
    assert first[0].fields == len(first[0].describe.fields)
    cache.touch(_key(), "object/account", START)
    clock.now = START + timedelta(days=2)
    second = service.pull(["Account"])
    assert second[0].outcome is PullOutcome.UNCHANGED
    assert source.calls == [("object", "Account"), ("since", "Account", START.isoformat())]
    assert service.age("Account") == timedelta(0)


def test_pull_takes_a_changed_object(cache: FileSchemaCache, clock: Clock) -> None:
    source = ConditionalSource()
    service = _service(source, cache, clock)
    service.pull(["Account"])
    source.changed = True
    assert service.pull(["Account"])[0].outcome is PullOutcome.FETCHED


def test_refresh_always_fetches_in_full(cache: FileSchemaCache, clock: Clock) -> None:
    source = ConditionalSource()
    service = _service(source, cache, clock)
    service.describe("Account")
    found = service.refresh(["Account", "Case"])
    assert [d.name for d in found] == ["Account", "Case"]
    assert source.calls == [("object", "Account"), ("object", "Account"), ("object", "Case")]
    assert service.pull(["Account"], refresh=True)[0].outcome is PullOutcome.FETCHED


def test_without_a_conditional_source_pull_uses_the_cache(
    cache: FileSchemaCache, clock: Clock
) -> None:
    source = FakeSource()
    service = _service(source, cache, clock)
    service.describe("Account")
    assert service.pull(["Account"])[0].outcome is PullOutcome.CACHED
    assert source.calls == [("object", "Account")]


def test_a_cache_without_times_has_no_age(clock: Clock) -> None:
    service = SchemaService(FakeSource(), MemoryCache(), _key(user=None), clock=clock)
    service.describe("Account")
    assert service.age("Account") is None


@pytest.mark.parametrize(
    "changed",
    [
        _key(user=canonical_user_id("005" + "D" * 12)),
        _key(org="00D" + "D" * 15),
        _key(version="61.0"),
    ],
    ids=["user", "org", "api-version"],
)
def test_a_new_identity_clears_the_environment(
    cache: FileSchemaCache, clock: Clock, changed: SchemaKey
) -> None:
    source = ConditionalSource()
    _service(source, cache, clock).describe("Account")
    again = _service(source, cache, clock, changed)
    assert cache.load(_key(), "object/account") is None
    again.describe("Account")
    assert source.calls == [("object", "Account"), ("object", "Account")]


def test_the_same_identity_keeps_the_cache(cache: FileSchemaCache, clock: Clock) -> None:
    source = ConditionalSource()
    _service(source, cache, clock).describe("Account")
    _service(source, cache, clock).describe("Account")
    assert source.calls == [("object", "Account")]


def test_a_key_without_a_user_never_clears(cache: FileSchemaCache, clock: Clock) -> None:
    source = ConditionalSource()
    _service(source, cache, clock).describe("Account")
    _service(source, cache, clock, _key(user=None)).describe("Account")
    assert source.calls == [("object", "Account")]
