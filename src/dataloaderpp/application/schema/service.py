"""Schema service (INT-024, §9.2): cache first, fetch on a miss, refresh on request.

Cache entries are ``global``, ``object/{name}`` and ``picklists/{name}/{record type}``,
with the object name in lower case. What comes back from the cache is validated again;
a damaged entry, or one for another object, is fetched afresh. Log lines carry counts and
the API version only: object and field names and picklist values can name a client.
"""

from __future__ import annotations

import logging
from typing import Final

from dataloaderpp.core.redaction import log_event
from dataloaderpp.core.schema import (
    MIN_API_VERSION,
    ApiVersion,
    GlobalDescribe,
    ObjectDescribe,
    RecordTypeNotFoundError,
    RecordTypePicklists,
    SchemaCache,
    SchemaKey,
    SchemaSource,
    SchemaWarning,
    UnsupportedApiVersionError,
    dependent_values,
    unknown_metadata,
)

_LOGGER: Final = logging.getLogger("dataloaderpp.schema")
GLOBAL_ENTRY: Final = "global"


class SchemaService:
    def __init__(
        self,
        source: SchemaSource,
        cache: SchemaCache,
        key: SchemaKey,
        *,
        logger: logging.Logger | None = None,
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

    def describe(self, object_name: str, *, refresh: bool = False) -> ObjectDescribe:
        entry = f"object/{object_name.lower()}"
        result = None if refresh else self._cached(entry, ObjectDescribe)
        if result is not None and result.name.lower() != object_name.lower():
            result = None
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
