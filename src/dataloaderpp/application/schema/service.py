"""Schema service (INT-024, §9.2): cache first, fetch on a miss, refresh on request.

Cache entries are ``global``, ``object/{name}`` and ``picklists/{name}/{record type}``,
with the object name in lower case. What comes back from the cache is validated again;
a damaged entry, or one for another object, is fetched afresh. Log lines carry counts and
the API version only: object and field names and picklist values can name a client.

INT-032 adds freshness. ``age`` says how long ago an entry was last checked, ``pull``
revalidates cached objects with one "changed since?" request each, ``refresh`` fetches in
full. When the key names the signed-in user, a change of org, user or API version clears the
environment's cache before anything is read from it.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Final

from dataloaderpp.core.redaction import log_event
from dataloaderpp.core.schema import (
    MIN_API_VERSION,
    NAME_PATTERN,
    ApiVersion,
    ConditionalSchemaSource,
    GlobalDescribe,
    ObjectDescribe,
    RecordTypeNotFoundError,
    RecordTypePicklists,
    SchemaCache,
    SchemaKey,
    SchemaNameInvalidError,
    SchemaNotCachedError,
    SchemaSource,
    SchemaWarning,
    TimedSchemaCache,
    UnsupportedApiVersionError,
    dependent_values,
    unknown_metadata,
)

_LOGGER: Final = logging.getLogger("dataloaderpp.schema")
GLOBAL_ENTRY: Final = "global"
_NAME: Final = re.compile(NAME_PATTERN)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _object_entry(object_name: str) -> str:
    """The cache entry of an object. A name that is not an API name refuses here, before
    the cache or the org is touched (0.4.0 review)."""
    if not isinstance(object_name, str) or not _NAME.fullmatch(object_name):
        raise SchemaNameInvalidError(
            "An object API name must start with a letter and hold only letters, digits and _."
        )
    return f"object/{object_name.lower()}"


class PullOutcome(StrEnum):
    """What ``pull`` did for one object."""

    FETCHED = "fetched"  # fetched in full: not cached, changed, or a refresh was asked for
    UNCHANGED = "unchanged"  # Salesforce said "not modified"; the cached copy is current
    CACHED = "cached"  # the source can't revalidate; the cached copy was used as it is


@dataclass(frozen=True, slots=True)
class PulledObject:
    name: str
    outcome: PullOutcome
    describe: ObjectDescribe

    @property
    def fields(self) -> int:
        return len(self.describe.fields)


class CachedOnlySource:
    """A source for working offline (INT-031): every request that the cache can't answer
    is refused, and nothing is asked of any org."""

    def global_describe(self) -> GlobalDescribe:
        raise SchemaNotCachedError

    def object_describe(self, object_name: str) -> ObjectDescribe:
        raise SchemaNotCachedError

    def record_type_picklists(self, object_name: str, record_type_id: str) -> RecordTypePicklists:
        raise SchemaNotCachedError


class SchemaService:
    def __init__(
        self,
        source: SchemaSource,
        cache: SchemaCache,
        key: SchemaKey,
        *,
        logger: logging.Logger | None = None,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        if ApiVersion(key.api_version) < ApiVersion(MIN_API_VERSION):
            raise UnsupportedApiVersionError(
                f"API version {key.api_version} is older than the minimum supported version "
                f"{MIN_API_VERSION}."
            )
        self._source = source
        self._cache = cache
        self._key = key
        self._logger = logger if logger is not None else _LOGGER
        self._clock = clock
        self._check_identity()

    def _check_identity(self) -> None:
        cache = self._cache
        if self._key.user_id is None or not isinstance(cache, TimedSchemaCache):
            return
        text = self._key.identity()
        if cache.stamp(self._key.environment_id) == text:
            return
        removed = cache.restamp(self._key.environment_id, text)
        self._log("cache_identity_changed", entries=removed)

    def _log(self, event: str, **fields: object) -> None:
        log_event(
            self._logger,
            logging.INFO,
            f"schema.{event}",
            api_version=self._key.api_version,
            **fields,
        )

    def _cached[M: (GlobalDescribe, ObjectDescribe, RecordTypePicklists)](
        self, entry: str, model: type[M]
    ) -> M | None:
        text = self._cache.load(self._key, entry)
        if text is None:
            return None
        try:
            return model.model_validate_json(text)
        except ValueError:
            self._log("cache_entry_damaged")
            return None

    def _store(
        self, entry: str, value: GlobalDescribe | ObjectDescribe | RecordTypePicklists
    ) -> None:
        self._cache.save(self._key, entry, value.model_dump_json())

    def objects(self, *, refresh: bool = False) -> GlobalDescribe:
        result = None if refresh else self._cached(GLOBAL_ENTRY, GlobalDescribe)
        hit = result is not None
        if result is None:
            result = self._source.global_describe()
            self._store(GLOBAL_ENTRY, result)
        self._log("objects", cached=hit, objects=len(result.objects))
        return result

    def _cached_object(self, object_name: str) -> ObjectDescribe | None:
        result = self._cached(_object_entry(object_name), ObjectDescribe)
        if result is not None and result.name.lower() != object_name.lower():
            return None
        return result

    def describe(self, object_name: str, *, refresh: bool = False) -> ObjectDescribe:
        entry = _object_entry(object_name)
        result = None if refresh else self._cached_object(object_name)
        hit = result is not None
        if result is None:
            result = self._source.object_describe(object_name)
            self._store(entry, result)
        self._log(
            "describe",
            cached=hit,
            fields=len(result.fields),
            record_types=len(result.record_types),
            warnings=len(unknown_metadata(result)),
        )
        return result

    def age(self, object_name: str) -> timedelta | None:
        """How long ago the cached describe was last checked; None if unknown or not cached."""
        cache = self._cache
        if not isinstance(cache, TimedSchemaCache):
            return None
        checked = cache.checked_at(self._key, _object_entry(object_name))
        if checked is None:
            return None
        return max(self._clock() - checked, timedelta(0))

    def refresh(self, object_names: Iterable[str]) -> list[ObjectDescribe]:
        """Fetch each object in full and replace its cached copy, in the order given."""
        return [self.describe(name, refresh=True) for name in object_names]

    def pull(self, object_names: Iterable[str], *, refresh: bool = False) -> list[PulledObject]:
        """Bring each object's cached describe up to date, as cheaply as the source allows."""
        return [self._pull_one(name, refresh=refresh) for name in object_names]

    def _pull_one(self, object_name: str, *, refresh: bool) -> PulledObject:
        cached = None if refresh else self._cached_object(object_name)
        if cached is None:
            found = self.describe(object_name, refresh=True)
            return PulledObject(found.name, PullOutcome.FETCHED, found)
        source, cache = self._source, self._cache
        if not isinstance(source, ConditionalSchemaSource) or not isinstance(
            cache, TimedSchemaCache
        ):
            self._log("pull", outcome=PullOutcome.CACHED.value)
            return PulledObject(cached.name, PullOutcome.CACHED, cached)
        entry = _object_entry(object_name)
        since = cache.checked_at(self._key, entry)
        if since is None:
            found = self.describe(object_name, refresh=True)
            return PulledObject(found.name, PullOutcome.FETCHED, found)
        changed = source.object_describe_since(object_name, since)
        if changed is None:
            cache.touch(self._key, entry, self._clock())
            self._log("pull", outcome=PullOutcome.UNCHANGED.value)
            return PulledObject(cached.name, PullOutcome.UNCHANGED, cached)
        self._store(entry, changed)
        self._log("pull", outcome=PullOutcome.FETCHED.value, fields=len(changed.fields))
        return PulledObject(changed.name, PullOutcome.FETCHED, changed)

    def picklists(
        self, object_name: str, record_type_id: str, *, refresh: bool = False
    ) -> RecordTypePicklists:
        describe = self.describe(object_name)
        known = {
            info.record_type_id[:15]
            for info in describe.record_types
            if info.active and info.available
        }
        if record_type_id[:15] not in known:
            raise RecordTypeNotFoundError(
                "That record type is not active and available on this object."
            )
        entry = f"picklists/{object_name.lower()}/{record_type_id}"
        result = None if refresh else self._cached(entry, RecordTypePicklists)
        if result is not None and result.record_type_id != record_type_id:
            result = None
        hit = result is not None
        if result is None:
            result = self._source.record_type_picklists(object_name, record_type_id)
            self._store(entry, result)
        self._log("picklists", cached=hit, fields=len(result.fields))
        return result

    def dependent_values(
        self,
        object_name: str,
        field_name: str,
        controlling_value: str | bool,
        *,
        record_type_id: str | None = None,
    ) -> tuple[str, ...]:
        describe = self.describe(object_name)
        picklists = None if record_type_id is None else self.picklists(object_name, record_type_id)
        return dependent_values(describe, field_name, controlling_value, picklists)

    def unknown_metadata(self, object_name: str) -> list[SchemaWarning]:
        return unknown_metadata(self.describe(object_name))

    def clear_cache(self) -> int:
        removed = self._cache.clear(self._key)
        self._log("cache_cleared", entries=removed)
        return removed
