"""``RecordFinder`` over SOQL on the GET-only transport (INT-028, VAL-04).

Each call sends ``SELECT Id, <key> FROM <object> WHERE <key> IN (...)`` with every value
escaped inside single quotes, follows result pages only on the same query path, and maps
refusals to typed errors. The query holds record values, so neither the query nor the
response body is ever put in an error message.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from typing import Final
from urllib.parse import quote

from dataloaderpp.connectors.salesforce.schema.client import HttpGet
from dataloaderpp.core.lookups import (
    MAX_BATCH_VALUES,
    LookupAccessDeniedError,
    LookupNameInvalidError,
    LookupQueryError,
    LookupResponseInvalidError,
)
from dataloaderpp.core.schema import MIN_API_VERSION, ApiVersion, UnsupportedApiVersionError

_NAME: Final = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,79}")
_RECORD_ID: Final = re.compile(r"[A-Za-z0-9]{18}")
_PAGE: Final = re.compile(r"[A-Za-z0-9-]{1,64}")
_ESCAPES: Final = {
    "\\": "\\\\",
    "'": "\\'",
    '"': '\\"',
    "\n": "\\n",
    "\r": "\\r",
    "\t": "\\t",
    "\b": "\\b",
    "\f": "\\f",
}
_NOT_VISIBLE: Final = frozenset({"INVALID_TYPE", "INVALID_FIELD"})


def soql_literal(value: str) -> str:
    """``value`` as a quoted SOQL string literal."""
    return "'" + "".join(_ESCAPES.get(char, char) for char in value) + "'"


def _checked(name: str) -> str:
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        raise LookupNameInvalidError(
            "An object or field API name must start with a letter and hold only letters, "
            "digits and _."
        )
    return name


class SoqlRecordFinder:
    """Find records by ID or key with one bounded, read-only query per call."""

    def __init__(self, http: HttpGet, api_version: str) -> None:
        version = ApiVersion(api_version)
        if version < ApiVersion(MIN_API_VERSION):
            raise UnsupportedApiVersionError(
                f"API version {version} is older than the minimum supported version "
                f"{MIN_API_VERSION}."
            )
        self._http = http
        self._query_path = f"/services/data/v{version}/query/"

    def find(
        self, object_name: str, key_field: str, values: Sequence[str]
    ) -> list[tuple[str, str]]:
        name = _checked(object_name)
        key = _checked(key_field)
        if not values:
            return []
        if len(values) > MAX_BATCH_VALUES:
            raise LookupQueryError(
                f"One lookup query takes at most {MAX_BATCH_VALUES} values; got {len(values)}."
            )
        is_id = key.lower() == "id"
        columns = "Id" if is_id else f"Id, {key}"
        listed = ", ".join(soql_literal(value) for value in values)
        soql = f"SELECT {columns} FROM {name} WHERE {key} IN ({listed})"  # noqa: S608 - names checked, values escaped
        path: str | None = f"{self._query_path}?q={quote(soql, safe='')}"
        found: list[tuple[str, str]] = []
        while path is not None:
            page = self._get(path)
            for record in _records(page):
                record_id = _record_id(record)
                found.append((record_id if is_id else _key(record, key), record_id))
            path = self._next(page)
        return found

    def _next(self, page: Mapping[str, object]) -> str | None:
        done = page.get("done")
        if done is True:
            return None
        url = page.get("nextRecordsUrl")
        if done is not False or not isinstance(url, str):
            raise LookupResponseInvalidError(
                "Salesforce answered the lookup query in an unexpected shape."
            )
        rest = url.removeprefix(self._query_path)
        if rest == url or not _PAGE.fullmatch(rest):
            raise LookupResponseInvalidError(
                "Salesforce pointed the next page of a lookup query somewhere else."
            )
        return url

    def _get(self, path: str) -> Mapping[str, object]:
        reply = self._http.get(path)
        if reply.status == 200:
            try:
                page = json.loads(reply.body)
            except ValueError:
                page = None
            if not isinstance(page, dict):
                raise LookupResponseInvalidError(
                    "Salesforce answered the lookup query in an unexpected shape."
                )
            return page
        if reply.status in (401, 403) or (
            reply.status == 400 and _error_codes(reply.body) & _NOT_VISIBLE
        ):
            raise LookupAccessDeniedError(
                "Salesforce refused the lookup query: the signed-in user cannot read that "
                "object or field."
            )
        raise LookupQueryError(f"Salesforce answered the lookup query with HTTP {reply.status}.")


def _error_codes(body: bytes) -> set[str]:
    try:
        errors = json.loads(body)
    except ValueError:
        return set()
    if not isinstance(errors, list):
        return set()
    return {
        error["errorCode"]
        for error in errors
        if isinstance(error, dict) and isinstance(error.get("errorCode"), str)
    }


def _records(page: Mapping[str, object]) -> list[Mapping[str, object]]:
    records = page.get("records")
    if not isinstance(records, list) or not all(isinstance(item, dict) for item in records):
        raise LookupResponseInvalidError(
            "Salesforce answered the lookup query in an unexpected shape."
        )
    return records


def _record_id(record: Mapping[str, object]) -> str:
    record_id = record.get("Id")
    if not isinstance(record_id, str) or not _RECORD_ID.fullmatch(record_id):
        raise LookupResponseInvalidError("A lookup answer held a record without a valid ID.")
    return record_id


def _key(record: Mapping[str, object], key: str) -> str:
    value = record.get(key)
    if not isinstance(value, str):
        raise LookupResponseInvalidError("A lookup answer held a record without its key.")
    return value


__all__ = ["SoqlRecordFinder", "soql_literal"]
