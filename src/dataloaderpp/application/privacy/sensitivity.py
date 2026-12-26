"""The org's sensitivity labels, cached beside the schema (INT-137, PRV-02).

Each object's labels are one cache entry, ``sensitivity/{object}``, in the environment's
schema cache, so they share its key and are cleared with it when the org, user or API
version changes. Without a source (offline) a miss is refused. Log lines carry counts
only: field names can name a client.
"""

from __future__ import annotations

import logging
import re
from typing import ClassVar, Final

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.privacy import ObjectSensitivity, SensitivitySource
from dataloaderpp.core.redaction import log_event
from dataloaderpp.core.schema import NAME_PATTERN, SchemaCache, SchemaKey, SchemaNameInvalidError

_LOGGER: Final = logging.getLogger("dataloaderpp.privacy")
_NAME: Final = re.compile(NAME_PATTERN)


class SensitivityNotCachedError(DataLoaderError):
    """Offline, and this object's sensitivity labels were never read."""

    code: ClassVar[str] = "privacy_sensitivity_not_cached"

    def __init__(self) -> None:
        super().__init__(
            "This object's sensitivity labels aren't saved on this computer yet. "
            "Connect to the environment to read them, read-only."
        )


def sensitivity_entry(object_name: str) -> str:
    if not isinstance(object_name, str) or not _NAME.fullmatch(object_name):
        raise SchemaNameInvalidError(
            "An object API name must start with a letter and hold only letters, digits and _."
        )
    return f"sensitivity/{object_name.lower()}"


class SensitivityService:
    """Cache first; read from the org on a miss or on ``refresh``."""

    def __init__(
        self,
        source: SensitivitySource | None,
        cache: SchemaCache,
        key: SchemaKey,
        *,
        logger: logging.Logger | None = None,
    ) -> None:
        self._source = source
        self._cache = cache
        self._key = key
        self._logger = logger if logger is not None else _LOGGER

    def _cached(self, entry: str, object_name: str) -> ObjectSensitivity | None:
        text = self._cache.load(self._key, entry)
        if text is None:
            return None
        try:
            found = ObjectSensitivity.model_validate_json(text)
        except ValueError:
            log_event(self._logger, logging.INFO, "privacy.sensitivity.cache_entry_damaged")
            return None
        return found if found.object_name.lower() == object_name.lower() else None

    def sensitivity(self, object_name: str, *, refresh: bool = False) -> ObjectSensitivity:
        entry = sensitivity_entry(object_name)
        found = None if refresh else self._cached(entry, object_name)
        hit = found is not None
        if found is None:
            if self._source is None:
                raise SensitivityNotCachedError
            found = self._source.sensitivity(object_name)
            self._cache.save(self._key, entry, found.model_dump_json())
        log_event(
            self._logger,
            logging.INFO,
            "privacy.sensitivity",
            cached=hit,
            fields=len(found.fields),
            marked=len(found.marked()),
        )
        return found
