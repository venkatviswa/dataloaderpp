"""``RestSoqlReader``: the SOQL workbench's reads over the GET-only transport (INT-025, §9.2).

``count`` runs the ``SELECT COUNT()`` preview; ``pages`` runs the query and follows
``nextRecordsUrl`` only on the same ``/query`` or ``/queryAll`` path. Records are flattened
for the grid: a relationship's fields become ``Owner.Name``, a sub-query becomes a count of
related records, every value becomes text and null stays none. The query holds client data,
so neither it nor a response body is ever put in an error message.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping
from typing import Final
from urllib.parse import quote

from dataloaderpp.connectors.salesforce.schema.client import HttpGet
from dataloaderpp.core.bulk_query import QueryOperation
from dataloaderpp.core.schema import MIN_API_VERSION, ApiVersion, UnsupportedApiVersionError
from dataloaderpp.core.soql import (
    SoqlAccessDeniedError,
    SoqlPage,
    SoqlRefusedError,
    SoqlResponseInvalidError,
)

_LOCATOR: Final = re.compile(r"[A-Za-z0-9-]{1,64}")
_CODE: Final = re.compile(r"[A-Z][A-Z0-9_]{1,63}")
_NOT_VISIBLE: Final = frozenset({"INVALID_TYPE", "INVALID_FIELD"})
_ODD: Final = "Salesforce answered the query in an unexpected shape."

Flat = dict[str, str | None]


class RestSoqlReader:
    """Read-only SOQL over REST: one count call, then the query's pages."""

    def __init__(self, http: HttpGet, api_version: str) -> None:
        version = ApiVersion(api_version)
        if version < ApiVersion(MIN_API_VERSION):
            raise UnsupportedApiVersionError(
                f"API version {version} is older than the minimum supported version "
                f"{MIN_API_VERSION}."
            )
        self._http = http
        self._base = f"/services/data/v{version}/"

    def _path(self, operation: QueryOperation) -> str:
        return f"{self._base}{operation.value}/"

    def count(self, soql: str, operation: QueryOperation) -> int:
        page = self._get(f"{self._path(operation)}?q={quote(soql, safe='')}")
        return _total(page)

    def pages(self, soql: str, operation: QueryOperation) -> Iterator[SoqlPage]:
        root = self._path(operation)
        path: str | None = f"{root}?q={quote(soql, safe='')}"
        columns: list[str] = []
        while path is not None:
            page = self._get(path)
            total = _total(page)
            flat = [_flatten(record) for record in _records(page)]
            for record in flat:
                for name, value in record.items():
                    if name in columns:
                        continue
                    if value is None and any(c.startswith(f"{name}.") for c in columns):
                        continue  # a null relationship whose fields are already columns
                    columns.append(name)
            yield SoqlPage(
                columns=tuple(columns),
                rows=tuple(tuple(record.get(name) for name in columns) for record in flat),
                total_size=total,
            )
            path = _next(page, root)

    def _get(self, path: str) -> Mapping[str, object]:
        reply = self._http.get(path)
        if reply.status == 200:
            try:
                page = json.loads(reply.body)
            except ValueError:
                page = None
            if not isinstance(page, dict):
                raise SoqlResponseInvalidError(_ODD)
            return page
        codes = _error_codes(reply.body)
        if reply.status in (401, 403) or (reply.status == 400 and codes & _NOT_VISIBLE):
            raise SoqlAccessDeniedError(
                "Salesforce refused the query: the signed-in user cannot read that object or "
                "field, or it doesn't exist in this org."
            )
        code = next((c for c in sorted(codes) if _CODE.fullmatch(c)), None)
        raise SoqlRefusedError(reply.status, code)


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


def _total(page: Mapping[str, object]) -> int:
    total = page.get("totalSize")
    if not isinstance(total, int) or isinstance(total, bool) or total < 0:
        raise SoqlResponseInvalidError(_ODD)
    return total


def _records(page: Mapping[str, object]) -> list[Mapping[str, object]]:
    records = page.get("records")
    if not isinstance(records, list) or not all(isinstance(item, dict) for item in records):
        raise SoqlResponseInvalidError(_ODD)
    return records


def _next(page: Mapping[str, object], root: str) -> str | None:
    done = page.get("done")
    if done is True:
        return None
    url = page.get("nextRecordsUrl")
    if done is not False or not isinstance(url, str):
        raise SoqlResponseInvalidError(_ODD)
    rest = url.removeprefix(root)
    if rest == url or not _LOCATOR.fullmatch(rest):
        raise SoqlResponseInvalidError("Salesforce pointed the next page of the query elsewhere.")
    return url


def _text(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float, str)):
        return str(value)
    return json.dumps(value, sort_keys=True)


def _flatten(record: Mapping[str, object], prefix: str = "") -> Flat:
    flat: Flat = {}
    for name, value in record.items():
        if name == "attributes":
            continue
        key = f"{prefix}{name}"
        if isinstance(value, dict) and "records" in value:
            size = value.get("totalSize")
            count = size if isinstance(size, int) and not isinstance(size, bool) else 0
            flat[key] = f"{count} related records"
        elif isinstance(value, dict):
            flat.update(_flatten(value, f"{key}."))
        else:
            flat[key] = _text(value)
    return flat


__all__ = ["RestSoqlReader"]
