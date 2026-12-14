"""``ReferenceReader`` over SOQL on the GET-only transport (INT-030, XREF-02).

Each call sends ``SELECT <fields> FROM <object> WHERE <key> IN (...)``, optionally joined
with one fixed condition from a closed list (queues only, the standard price book only).
Names are checked, every value is escaped inside single quotes, result pages are followed
only on the same query path, and refusals map to typed errors. Queries and answers hold
usernames and keys, so neither is ever put in an error message.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Final
from urllib.parse import quote

from dataloaderpp.connectors.salesforce.lookups import soql_literal
from dataloaderpp.connectors.salesforce.schema.client import HttpGet
from dataloaderpp.core.lookups import MAX_BATCH_VALUES
from dataloaderpp.core.schema import MIN_API_VERSION, ApiVersion, UnsupportedApiVersionError
from dataloaderpp.core.xref import (
    CONDITION_SOQL,
    ReferenceQuery,
    ReferenceRecord,
    XrefAccessDeniedError,
    XrefNameInvalidError,
    XrefQueryError,
    XrefResponseInvalidError,
)

_NAME: Final = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,79}")
_RECORD_ID: Final = re.compile(r"[A-Za-z0-9]{18}")
_PAGE: Final = re.compile(r"[A-Za-z0-9-]{1,64}")
_NOT_VISIBLE: Final = frozenset({"INVALID_TYPE", "INVALID_FIELD"})
_SHAPE: Final = "Salesforce answered the reference query in an unexpected shape."


def _checked(name: str) -> str:
    if not _NAME.fullmatch(name):
        raise XrefNameInvalidError(
            "An object or field API name must start with a letter and hold only letters, "
            "digits and _."
        )
    return name


def _where(query: ReferenceQuery) -> str:
    parts: list[str] = []
    if query.key_field is not None:
        listed = ", ".join(soql_literal(value) for value in query.values)
        parts.append(f"{_checked(query.key_field)} IN ({listed})")
    if query.condition is not None:
        parts.append(CONDITION_SOQL[query.condition])
    return " AND ".join(parts)


class SoqlReferenceReader:
    """Read reference records with one bounded, read-only query per call."""

    def __init__(self, http: HttpGet, api_version: str) -> None:
        version = ApiVersion(api_version)
        if version < ApiVersion(MIN_API_VERSION):
            raise UnsupportedApiVersionError(
                f"API version {version} is older than the minimum supported version "
                f"{MIN_API_VERSION}."
            )
        self._http = http
        self._query_path = f"/services/data/v{version}/query/"

    def read(self, query: ReferenceQuery) -> list[ReferenceRecord]:
        name = _checked(query.object_name)
        fields = tuple(_checked(item) for item in query.fields)
        if query.key_field is None and query.condition is None:
            raise XrefQueryError("A reference query needs a key field or a fixed condition.")
        if len(query.values) > MAX_BATCH_VALUES:
            raise XrefQueryError(
                f"One reference query takes at most {MAX_BATCH_VALUES} values; "
                f"got {len(query.values)}."
            )
        where = _where(query)
        if query.key_field is not None and not query.values:
            return []
        soql = f"SELECT {', '.join(fields)} FROM {name} WHERE {where}"  # noqa: S608 - names checked, values escaped
        path: str | None = f"{self._query_path}?q={quote(soql, safe='')}"
        found: list[ReferenceRecord] = []
        while path is not None:
            page = self._get(path)
            found.extend(_record(item, fields) for item in _records(page))
            path = self._next(page)
        return found

    def _next(self, page: Mapping[str, object]) -> str | None:
        done = page.get("done")
        if done is True:
            return None
        url = page.get("nextRecordsUrl")
        if done is not False or not isinstance(url, str):
            raise XrefResponseInvalidError(_SHAPE)
        rest = url.removeprefix(self._query_path)
        if rest == url or not _PAGE.fullmatch(rest):
            raise XrefResponseInvalidError(
                "Salesforce pointed the next page of a reference query somewhere else."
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
                raise XrefResponseInvalidError(_SHAPE)
            return page
        if reply.status in (401, 403) or (
            reply.status == 400 and _error_codes(reply.body) & _NOT_VISIBLE
        ):
            raise XrefAccessDeniedError(
                "Salesforce refused the reference query: the signed-in user cannot read that "
                "object or field."
            )
        raise XrefQueryError(f"Salesforce answered the reference query with HTTP {reply.status}.")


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
        raise XrefResponseInvalidError(_SHAPE)
    return records


def _record(raw: Mapping[str, object], fields: tuple[str, ...]) -> ReferenceRecord:
    """The asked fields of one record; anything else in the answer is dropped."""
    record_id = raw.get("Id")
    if not isinstance(record_id, str) or not _RECORD_ID.fullmatch(record_id):
        raise XrefResponseInvalidError("A reference answer held a record without a valid ID.")
    record: ReferenceRecord = {}
    for name in fields:
        value = raw.get(name)
        if value is not None and not isinstance(value, str | bool):
            raise XrefResponseInvalidError("A reference answer held a value of the wrong type.")
        record[name] = value
    return record


__all__ = ["SoqlReferenceReader"]
