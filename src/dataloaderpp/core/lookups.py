"""Lookup references checked against the target org (INT-028, VAL-04, VAL-05, VAL-06).

A lookup value is either a target record ID or, when the mapping entry names a
``lookup``, a parent's key that resolves to one. The check asks the org with bounded,
set-based, read-only queries through a ``RecordFinder`` and records only where a row
failed: its lineage number, the field and a check code. Query text holds values, so it is
never logged or quoted in an error.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import ClassVar, Final, Protocol

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.mapping import Readiness, worst
from dataloaderpp.core.models import Count, _Contract
from dataloaderpp.core.preflight import CheckCount

LOOKUP_CHECKS: Final[dict[str, Readiness]] = {
    "lookup_not_a_reference": Readiness.BLOCKED,
    "lookup_object_not_allowed": Readiness.BLOCKED,
    "lookup_key_invalid": Readiness.BLOCKED,
    "lookup_bad_id": Readiness.BLOCKED,
    "lookup_wrong_object": Readiness.BLOCKED,
    "lookup_not_found": Readiness.BLOCKED,
    "lookup_ambiguous": Readiness.BLOCKED,
    "lookup_unchecked": Readiness.UNKNOWN,
}

MAX_BATCH_VALUES: Final = 200
MAX_BATCH_CHARS: Final = 8000
KEY_FIELD_TYPES: Final = frozenset({"string", "email"})


class RecordFinder(Protocol):
    """Find target records of ``object_name`` whose ``key_field`` is one of ``values``.

    One call is one bounded batch: at most ``MAX_BATCH_VALUES`` values and
    ``MAX_BATCH_CHARS`` characters of values. Returns ``(key, record_id)`` pairs, the key
    as the org holds it and the 18-character record ID. Raises ``LookupAccessDeniedError``
    when the org will not let the user read that object or field."""

    def find(
        self, object_name: str, key_field: str, values: Sequence[str]
    ) -> list[tuple[str, str]]: ...


class LookupAccessDeniedError(DataLoaderError):
    code: ClassVar[str] = "lookup_access_denied"


class LookupQueryError(DataLoaderError):
    code: ClassVar[str] = "lookup_query_failed"


class LookupResponseInvalidError(DataLoaderError):
    code: ClassVar[str] = "lookup_response_invalid"


class LookupNameInvalidError(DataLoaderError):
    code: ClassVar[str] = "lookup_name_invalid"


class LookupTableError(DataLoaderError):
    code: ClassVar[str] = "lookup_not_a_table"

    def __init__(self) -> None:
        super().__init__("That file is not a workspace table: it has no lineage column first.")


class LookupReport(_Contract):
    """Rows by state and counts by check and field. ``queries`` is how many batches were
    sent, for the API budget; ``fields`` how many lookup fields were checked."""

    readiness: Readiness
    rows: Count = 0
    rows_ready: Count = 0
    rows_blocked: Count = 0
    rows_unchecked: Count = 0
    fields: Count = 0
    queries: Count = 0
    counts: tuple[CheckCount, ...] = ()


def lookup_readiness(counts: tuple[CheckCount, ...]) -> Readiness:
    """The worst readiness of every check that found a row; ready when none did."""
    return worst([count.readiness for count in counts if count.rows])


def batches(values: Sequence[str]) -> list[list[str]]:
    """``values`` in order, cut into batches within ``MAX_BATCH_VALUES`` values and
    ``MAX_BATCH_CHARS`` characters. A single value longer than the character limit is a
    batch of its own."""
    cut: list[list[str]] = []
    batch: list[str] = []
    size = 0
    for value in values:
        if batch and (len(batch) == MAX_BATCH_VALUES or size + len(value) > MAX_BATCH_CHARS):
            cut.append(batch)
            batch, size = [], 0
        batch.append(value)
        size += len(value)
    if batch:
        cut.append(batch)
    return cut


__all__ = [
    "KEY_FIELD_TYPES",
    "LOOKUP_CHECKS",
    "MAX_BATCH_CHARS",
    "MAX_BATCH_VALUES",
    "LookupAccessDeniedError",
    "LookupNameInvalidError",
    "LookupQueryError",
    "LookupReport",
    "LookupResponseInvalidError",
    "LookupTableError",
    "RecordFinder",
    "batches",
    "lookup_readiness",
]
