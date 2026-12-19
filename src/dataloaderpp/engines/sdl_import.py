"""Data Loader ``.sdl`` mapping files to mapping files (INT-029, VAL-09, AC-28).

An ``.sdl`` file is a Java properties file: one ``source=destination`` pair per line,
``#`` and ``!`` comments, backslash escapes. Import files have the source on the left;
export files the reverse. A source in double quotes is a constant, and a constant may fill
several comma-separated fields. A destination written ``Relationship:Field`` (or
``Object:Relationship.Field`` for a field that can point to several objects) is Data
Loader's external ID lookup, turned into the reference field with a ``lookup`` when a
describe says which field and object it means.

Where Java's reader and the obvious reading of a line differ, the line is reported rather
than read either way: a key with an unescaped space inside, a continued line, an unknown
escape. Two readings are kept on purpose. The separator is the first unescaped ``=``, and
only a line without one splits on ``:``, so ``Account:Key__c=column`` in an export file is
read as Data Loader wrote it, escaped or not. A quoted constant runs to its closing quote,
so spaces, ``=`` and ``:`` inside it need no escape.

Problems carry codes and line numbers only; the log holds counts.
"""

from __future__ import annotations

import logging
import re
from typing import Final

from dataloaderpp.core.mapping import (
    MAX_MAPPING_BYTES,
    FieldEntry,
    Lookup,
    MappingTooLargeError,
    Operation,
)
from dataloaderpp.core.mapping_import import (
    Direction,
    ImportOptions,
    ImportProblem,
    MappingImport,
    ProblemCode,
    assemble,
    entry,
)
from dataloaderpp.core.redaction import log_event
from dataloaderpp.core.schema import NAME_PATTERN, ObjectDescribe

_LOG = logging.getLogger("dataloaderpp.mapping_import")
_NAME: Final = re.compile(NAME_PATTERN)
_LINES: Final = re.compile(r"\r\n|\r|\n")
_BLANKS: Final = " \t\f"
_SIMPLE_ESCAPES: Final = {"t": "\t", "n": "\n", "r": "\r", "f": "\f"}
_LITERAL_ESCAPES: Final = frozenset(' :=\\#!"')
_HEX: Final = frozenset("0123456789abcdefABCDEF")
_BOM: Final = "﻿"

Target = tuple[str, Lookup | None]


def _decode(data: bytes) -> str:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    return text.removeprefix(_BOM)


def _unescaped(text: str, wanted: str) -> int | None:
    """The index of the first character of ``wanted`` that no backslash escapes."""
    index = 0
    while index < len(text):
        char = text[index]
        if char == "\\":
            index += 2
            continue
        if char in wanted:
            return index
        index += 1
    return None


def _continued(line: str) -> bool:
    """A line ending in an odd run of backslashes continues on the next (Java)."""
    return (len(line) - len(line.rstrip("\\"))) % 2 == 1


def _unescape(text: str) -> str | None:
    """The text with escapes resolved, or None for an escape Data Loader does not write."""
    out: list[str] = []
    index = 0
    while index < len(text):
        char = text[index]
        if char != "\\":
            out.append(char)
            index += 1
            continue
        nxt = text[index + 1 : index + 2]
        if nxt in _SIMPLE_ESCAPES:
            out.append(_SIMPLE_ESCAPES[nxt])
            index += 2
        elif nxt and nxt in _LITERAL_ESCAPES:
            out.append(nxt)
            index += 2
        elif nxt == "u" and len(digits := text[index + 2 : index + 6]) == 4 and set(digits) <= _HEX:
            out.append(chr(int(digits, 16)))
            index += 6
        else:
            return None
    text = "".join(out)
    try:  # a character past the BMP is written as two \u escapes, a surrogate pair
        return text.encode("utf-16", "surrogatepass").decode("utf-16")
    except UnicodeDecodeError:
        return None


def _split(line: str) -> tuple[str, str] | None:
    """The raw key and raw value of a line, escapes still in place."""
    text = line.lstrip(_BLANKS)
    if text.startswith('"'):
        end = _unescaped(text[1:], '"')
        if end is None:
            return None
        key, rest = text[: end + 2], text[end + 2 :].lstrip(_BLANKS)
        if not rest or rest[0] not in "=:":
            return None
        return key, rest[1:]
    index = _unescaped(text, "=")
    if index is None:
        index = _unescaped(text, ":")
    if index is None:
        return None
    return text[:index], text[index + 1 :]


def _plain(raw: str) -> str | None:
    """An unquoted key or value: trimmed, no unescaped blank inside, escapes resolved."""
    trimmed = raw.strip(_BLANKS)
    if _unescaped(trimmed, _BLANKS) is not None:
        return None
    text = _unescape(trimmed)
    return text or None


def _relationship(text: str, describe: ObjectDescribe | None) -> Target | ProblemCode:
    first, rest = text.split(":", 1)
    if ":" in rest or rest.count(".") > 1:
        return "relationship_unresolved"
    if "." in rest:
        wanted, (relationship, key) = first, rest.split(".")
        names = [wanted, relationship, key]
    else:
        wanted, relationship, key = None, first, rest
        names = [relationship, key]
    if not all(_NAME.fullmatch(name) for name in names):
        return "name_invalid"
    if describe is None:
        return "relationship_unresolved"
    found = [
        item
        for item in describe.fields
        if item.reference_to
        and item.relationship_name is not None
        and item.relationship_name.lower() == relationship.lower()
    ]
    if not found:
        return "relationship_unresolved"
    field = found[0]
    if wanted is None:
        parents = list(field.reference_to) if len(field.reference_to) == 1 else []
    else:
        parents = [name for name in field.reference_to if name.lower() == wanted.lower()]
    if not parents:
        return "relationship_unresolved"
    return field.name, Lookup(object=parents[0], field=key)


def _target(text: str, describe: ObjectDescribe | None) -> Target | ProblemCode:
    if ":" in text:
        return _relationship(text, describe)
    if "." in text:
        return "relationship_unresolved"
    if not _NAME.fullmatch(text):
        return "name_invalid"
    return text, None


def _targets(text: str, describe: ObjectDescribe | None) -> list[Target] | ProblemCode:
    resolved: list[Target] = []
    for part in text.split(","):
        target = _target(part.strip(), describe)
        if isinstance(target, str):
            return target
        resolved.append(target)
    return resolved


def _source(raw_key: str) -> tuple[str | None, str | None] | ProblemCode:
    """The (column, constant) an import file's key names."""
    if raw_key.startswith('"'):
        constant = _unescape(raw_key[1:-1])
        if constant is None:
            return "line_invalid"
        if not any(char.isalnum() for char in constant):
            return "constant_invalid"
        return None, constant
    column = _plain(raw_key)
    if column is None:
        return "line_invalid"
    return column, None


def _export_column(raw: str) -> tuple[str, None] | tuple[None, ProblemCode]:
    """An export file's right side: the one column a field is read from, or a problem."""
    trimmed = raw.strip(_BLANKS)
    value = _unescape(trimmed)
    if not value:
        return None, "line_invalid"
    if "," in value:
        return None, "columns_to_many_fields"
    if _unescaped(trimmed, _BLANKS) is not None:
        return None, "line_invalid"
    return value, None


def _sides(
    raw_key: str, raw_value: str, options: ImportOptions, describe: ObjectDescribe | None
) -> tuple[str | None, str | None, list[Target]] | ProblemCode:
    """The (column, constant, targets) a line names, whichever side the source is on."""
    if options.direction is Direction.IMPORT:
        source = _source(raw_key)
        if isinstance(source, str):
            return source
        value = _unescape(raw_value.strip(_BLANKS))
        if not value:
            return "line_invalid"
        targets = _targets(value, describe)
        if isinstance(targets, str):
            return targets
        return source[0], source[1], targets
    if raw_key.startswith('"'):  # an export file's left side is a field, never a constant
        return "name_invalid"
    key = _plain(raw_key)
    if key is None:
        return "line_invalid"
    targets = _targets(key, describe)
    if isinstance(targets, str):
        return targets
    column, problem = _export_column(raw_value)
    if column is None:
        return problem or "line_invalid"
    return column, None, targets


def _line(
    line: str, number: int, options: ImportOptions, describe: ObjectDescribe | None
) -> list[FieldEntry] | ImportProblem:
    split = None if _continued(line) else _split(line)
    sides = "line_invalid" if split is None else _sides(*split, options, describe)
    if isinstance(sides, str):
        return ImportProblem(code=sides, line=number)
    column, constant, targets = sides
    if column is not None and (len(targets) > 1 or "," in column):
        return ImportProblem(code="columns_to_many_fields", line=number)
    if constant is not None and options.operation is Operation.DELETE:
        return ImportProblem(code="constant_not_allowed", line=number)
    entries: list[FieldEntry] = []
    for name, lookup in targets:
        values = {"target": name, "source": column, "constant": constant, "lookup": lookup}
        made = entry(number, values)
        if isinstance(made, ImportProblem):
            return made
        entries.append(made)
    return entries


def parse_sdl(
    data: bytes, options: ImportOptions, *, describe: ObjectDescribe | None = None
) -> MappingImport:
    """Import the ``.sdl`` file ``data`` (at most ``MAX_MAPPING_BYTES``) as a mapping for
    ``options``. ``describe`` is the object's describe, used only to resolve relationship
    targets; unknown fields are kept for the mapping check to report."""
    if len(data) > MAX_MAPPING_BYTES:
        raise MappingTooLargeError
    entries: list[FieldEntry] = []
    problems: list[ImportProblem] = []
    for number, line in enumerate(_LINES.split(_decode(data)), start=1):
        stripped = line.lstrip(_BLANKS)
        if not stripped or stripped[0] in "#!":
            continue
        outcome = _line(line, number, options, describe)
        if isinstance(outcome, ImportProblem):
            problems.append(outcome)
        else:
            entries += outcome
    result = assemble(options, entries, problems)
    log_event(
        _LOG,
        logging.INFO,
        "mapping.imported",
        format="sdl",
        direction=options.direction.value,
        fields=len(entries),
        problems=len(problems),
    )
    return result


__all__ = ["parse_sdl"]
