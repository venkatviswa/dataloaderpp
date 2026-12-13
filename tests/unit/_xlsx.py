"""Synthetic workbooks for the XLSX import tests (INT-010). Every value is made up."""

from __future__ import annotations

import io
import zipfile
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any

from openpyxl import Workbook


def workbook(
    path: Path,
    sheets: Sequence[tuple[str, Iterable[Sequence[Any]]]],
    *,
    hidden: Iterable[str] = (),
    cells: dict[str, dict[str, Any]] | None = None,
) -> Path:
    """Write ``sheets`` (name, rows) to ``path``; ``cells`` sets single cells by sheet and
    coordinate, for blocks that do not start at A1."""
    book = Workbook()
    first = True
    for name, rows in sheets:
        sheet = book.active if first else book.create_sheet()
        assert sheet is not None
        first = False
        sheet.title = name
        for row in rows:
            sheet.append(list(row))
        if name in set(hidden):
            sheet.sheet_state = "hidden"
        for coordinate, value in (cells or {}).get(name, {}).items():
            sheet[coordinate] = value
    book.save(path)
    return path


def rewrite(path: Path, target: Path, change: Callable[[str, bytes], bytes | None]) -> Path:
    """Copy the workbook at ``path`` to ``target``, passing each part through ``change``;
    a part for which it returns None is copied unchanged."""
    with zipfile.ZipFile(path) as source:
        parts = {name: source.read(name) for name in source.namelist()}
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as out:
        for name, data in parts.items():
            changed = change(name, data)
            out.writestr(name, data if changed is None else changed)
    target.write_bytes(buffer.getvalue())
    return target


def with_extra_parts(path: Path, target: Path, parts: dict[str, bytes]) -> Path:
    """Copy the workbook and add ``parts``."""
    target.write_bytes(path.read_bytes())
    with zipfile.ZipFile(target, "a", zipfile.ZIP_DEFLATED) as out:
        for name, data in parts.items():
            out.writestr(name, data)
    return target


def sheet_xml_with_doctype(data: bytes, doctype: str, old: str, new: str) -> bytes:
    """Put ``doctype`` before the sheet's root element and replace ``old`` with ``new``."""
    text = data.decode("utf-8")
    if text.startswith("<?xml"):
        text = text.split("?>", 1)[1]
    return ('<?xml version="1.0"?>' + doctype + text.replace(old, new, 1)).encode("utf-8")
