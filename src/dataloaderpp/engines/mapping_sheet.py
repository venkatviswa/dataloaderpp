"""Excel mapping sheets to mapping files (INT-029, VAL-10, AC-28).

The sheet follows the documented template (Source Column, Target Object, Target Field,
Transform, Constant, Lookup/Translation Key, Notes), or a header map says which of its
headers stands for each. Headers are compared trimmed and without case, in any order.
Each row with a Target Field becomes one entry; rows for another object are skipped and
counted, blank and notes-only rows are ignored, and a row the import cannot read is left
out and reported with the row number Excel shows.

The workbook is read through INT-010's guarded reader: values only (a formula reads as the
value Excel last saved), macros never run, external links dropped, zip bombs refused unread.
Problems carry codes and row numbers only; the log holds counts.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Final

from dataloaderpp.core.imports import XlsxOptions
from dataloaderpp.core.mapping import FieldEntry, Lookup, Operation
from dataloaderpp.core.mapping_import import (
    HEADER_KEYS,
    TEMPLATE_HEADERS,
    HeaderMap,
    ImportOptions,
    ImportProblem,
    MappingHeadersMissingError,
    MappingImport,
    ProblemCode,
    assemble,
    entry,
    header_key,
)
from dataloaderpp.core.redaction import log_event
from dataloaderpp.core.schema import NAME_PATTERN
from dataloaderpp.engines.xlsx_import import read_used_block

_LOG = logging.getLogger("dataloaderpp.mapping_import")
_NAME: Final = re.compile(NAME_PATTERN)
_VALUE_KEYS: Final = tuple(key for key in HEADER_KEYS if key != "notes")


def _columns(header: list[str | None], headers: HeaderMap | None) -> dict[str, int]:
    """Which column holds each template header the sheet has."""
    wanted = dict(zip(HEADER_KEYS, TEMPLATE_HEADERS, strict=True))
    if headers is not None:
        wanted |= headers.names()
    by_text: dict[str, list[str]] = {}
    for key, text in wanted.items():
        by_text.setdefault(header_key(text), []).append(key)
    found: dict[str, int] = {}
    for index, cell in enumerate(header):
        keys = by_text.get(header_key(cell or ""), []) if cell else []
        if len(keys) > 1 or (keys and keys[0] in found):
            raise MappingHeadersMissingError
        if keys:
            found[keys[0]] = index
    if "target_field" not in found or not {"source_column", "constant"} & found.keys():
        raise MappingHeadersMissingError
    return found


def _lookup(text: str) -> Lookup | None:
    parts = text.split(".")
    if len(parts) != 2 or not all(_NAME.fullmatch(part) for part in parts):
        return None
    return Lookup(object=parts[0], field=parts[1])


def _row(cells: dict[str, str | None], options: ImportOptions) -> FieldEntry | ProblemCode:
    target, source, constant = cells["target_field"], cells["source_column"], cells["constant"]
    if cells["transform"] is not None:
        return "transform_not_imported"
    if target is None:
        return "no_target"
    if source is not None and constant is not None:
        return "source_and_constant"
    if source is None and constant is None:
        return "no_source"
    if not _NAME.fullmatch(target):
        return "name_invalid"
    lookup = None
    if cells["lookup_key"] is not None:
        lookup = _lookup(cells["lookup_key"])
        if lookup is None:
            return "lookup_key_invalid"
    if constant is not None and options.operation is Operation.DELETE:
        return "constant_not_allowed"
    made = entry(1, {"target": target, "source": source, "constant": constant, "lookup": lookup})
    return made.code if isinstance(made, ImportProblem) else made


def read_mapping_sheet(
    source: Path,
    options: ImportOptions,
    *,
    headers: HeaderMap | None = None,
    sheet: str | None = None,
) -> MappingImport:
    """Import the mapping sheet ``sheet`` of the workbook ``source`` (the first visible
    sheet when None) as a mapping for ``options``."""
    _, first_row, block = read_used_block(source, XlsxOptions(sheet_name=sheet))
    columns = _columns(block[0], headers)
    entries: list[FieldEntry] = []
    problems: list[ImportProblem] = []
    skipped = 0
    for offset, row in enumerate(block[1:], start=1):
        cells: dict[str, str | None] = {}
        for key in _VALUE_KEYS:
            text = row[columns[key]] if key in columns else None
            cells[key] = text.strip() or None if text is not None else None
        if all(value is None for value in cells.values()):
            continue
        wanted = cells["target_object"]
        if wanted is not None and header_key(wanted) != header_key(options.object):
            skipped += 1
            continue
        outcome = _row(cells, options)
        if isinstance(outcome, str):
            problems.append(ImportProblem(code=outcome, line=first_row + offset))
        else:
            entries.append(outcome)
    result = assemble(options, entries, problems, skipped)
    log_event(
        _LOG,
        logging.INFO,
        "mapping.imported",
        format="xlsx",
        fields=len(entries),
        problems=len(problems),
        skipped_rows=skipped,
    )
    return result


__all__ = ["read_mapping_sheet"]
