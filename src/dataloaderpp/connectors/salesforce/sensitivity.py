"""``SoqlSensitivitySource``: the org's own sensitivity labels for one object (INT-137, PRV-02).

Describe calls don't return a field's Data Sensitivity Level or Compliance Categorization,
so one read-only SOQL query on ``FieldDefinition`` per object reads them. The object name
is checked as an API name before it goes into the query. A label that isn't plain text is
left out rather than kept. Nothing here writes to the org.
"""

from __future__ import annotations

import re
from typing import Final

from dataloaderpp.core.bulk_query import QueryOperation
from dataloaderpp.core.privacy import (
    MAX_COMPLIANCE_TAGS,
    FieldSensitivity,
    ObjectSensitivity,
)
from dataloaderpp.core.schema import NAME_PATTERN, SchemaNameInvalidError
from dataloaderpp.core.soql import SoqlReader, SoqlResponseInvalidError

_NAME: Final = re.compile(NAME_PATTERN)
_LABEL: Final = re.compile(r"^[A-Za-z0-9_ ]{1,40}$")
_ODD: Final = "Salesforce answered the sensitivity query in an unexpected shape."
_COLUMNS: Final = ("QualifiedApiName", "SecurityClassification", "ComplianceGroup")


def sensitivity_query(object_name: str) -> str:
    """The query for one object; refuses a name that is not an API name."""
    if not isinstance(object_name, str) or not _NAME.fullmatch(object_name):
        raise SchemaNameInvalidError(
            "An object API name must start with a letter and hold only letters, digits and _."
        )
    select = ", ".join(_COLUMNS)
    where = f"EntityDefinition.QualifiedApiName = '{object_name}'"
    return f"SELECT {select} FROM FieldDefinition WHERE {where}"  # noqa: S608 - checked API name


def _label(value: str | None) -> str | None:
    text = (value or "").strip()
    return text if _LABEL.fullmatch(text) else None


def _tags(value: str | None) -> tuple[str, ...]:
    tags: list[str] = []
    for part in (value or "").split(";"):
        tag = _label(part)
        if tag is not None and tag not in tags:
            tags.append(tag)
    return tuple(tags[:MAX_COMPLIANCE_TAGS])


def _cell(row: tuple[str | None, ...], where: dict[str, int], column: str) -> str | None:
    index = where.get(column)
    return row[index] if index is not None else None


class SoqlSensitivitySource:
    """Reads ``FieldDefinition`` labels with the workbench's read-only SOQL reader."""

    def __init__(self, reader: SoqlReader) -> None:
        self._reader = reader

    def sensitivity(self, object_name: str) -> ObjectSensitivity:
        soql = sensitivity_query(object_name)
        fields: dict[str, FieldSensitivity] = {}
        for page in self._reader.pages(soql, QueryOperation.QUERY):
            if page.rows and "QualifiedApiName" not in page.columns:
                raise SoqlResponseInvalidError(_ODD)
            where = {name: i for i, name in enumerate(page.columns)}
            for row in page.rows:
                name = _cell(row, where, "QualifiedApiName")
                if name is None or not _NAME.fullmatch(name) or name.lower() in fields:
                    continue
                fields[name.lower()] = FieldSensitivity(
                    field=name,
                    level=_label(_cell(row, where, "SecurityClassification")),
                    compliance=_tags(_cell(row, where, "ComplianceGroup")),
                )
        return ObjectSensitivity(object_name=object_name, fields=tuple(fields.values()))
