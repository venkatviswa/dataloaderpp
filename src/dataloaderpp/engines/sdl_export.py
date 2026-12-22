"""A mapping as a Data Loader ``.sdl`` file (INT-117, VAL-09).

The file is an import-direction properties file, the kind ``parse_sdl`` reads by default:
the column on the left, the field on the right, a constant in double quotes. A lookup by a
parent's key is written ``Relationship:Key``, or ``Object:Relationship.Key`` for a field that
can point at more than one object, which is how Data Loader names an external ID lookup.
The relationship comes from the object's fields when they are given; without them it is
taken from the field's name (``ParentId`` to ``Parent``, ``Contact__c`` to ``Contact__r``)
and the field is listed in ``guessed``.

Everything outside printable ASCII is written as a ``\\uXXXX`` escape, so Java's properties
reader, which reads ISO-8859-1, gets the same text. What the format can't carry is left out
of the file and named in ``left_out``, for the caller to show before anything is written:
the upsert key (Data Loader asks for it when the load starts), the description, a second
field filled from the same column (one line per column), a blank-sets-null mark (Data
Loader has one setting for the whole load), a constant with no letter or digit (Data
Loader's reader refuses it) and a column of users' emails, usernames or federation IDs
(Data Loader sends the column as it is, so it needs user IDs).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Final, Literal

from dataloaderpp.core.mapping import FieldEntry, Mapping
from dataloaderpp.core.schema import FieldInfo, ObjectDescribe


class ExportFormat(StrEnum):
    """The two files a mapping can be exported as."""

    JSON = "json"
    SDL = "sdl"


SUFFIXES: Final = {ExportFormat.JSON: ".mapping.json", ExportFormat.SDL: ".sdl"}

LeftOutCode = Literal[
    "upsert_key", "description", "second_field", "clear", "constant_unwritable", "user_match"
]


@dataclass(frozen=True, slots=True)
class LeftOut:
    """Something the mapping holds that the ``.sdl`` file can't."""

    code: LeftOutCode
    target: str | None = None


@dataclass(frozen=True, slots=True)
class SdlExport:
    text: str
    left_out: tuple[LeftOut, ...] = ()
    guessed: tuple[str, ...] = ()


_KEY_ESCAPES: Final = {"\t": "\\t", "\n": "\\n", "\r": "\\r", "\f": "\\f", "\\": "\\\\"}
_KEY_LITERALS: Final = frozenset(' =:#!"')


def _char(char: str) -> str:
    """A character as Java writes it outside printable ASCII: ``\\uXXXX``, a surrogate
    pair for a character past the Basic Multilingual Plane."""
    if " " <= char <= "~":
        return char
    data = char.encode("utf-16-be")
    return "".join(
        f"\\u{int.from_bytes(data[i : i + 2], 'big'):04x}" for i in range(0, len(data), 2)
    )


def _key(column: str) -> str:
    """A column name as a properties key: blanks, separators, comment marks and a quote
    escaped, so it reads back as itself and never as a constant."""
    out: list[str] = []
    last = len(column) - 1
    for index, char in enumerate(column):
        if char in _KEY_ESCAPES:
            out.append(_KEY_ESCAPES[char])
        elif char == " " and index == last:
            out.append("\\u0020")  # a trailing blank would be trimmed even when escaped
        elif char in _KEY_LITERALS:
            out.append("\\" + char)
        else:
            out.append(_char(char))
    return "".join(out)


def _constant(value: str) -> str:
    """A constant as a quoted key; inside the quotes only quotes and escapes need one."""
    out: list[str] = []
    for char in value:
        if char in _KEY_ESCAPES:
            out.append(_KEY_ESCAPES[char])
        elif char == '"':
            out.append('\\"')
        else:
            out.append(_char(char))
    return f'"{"".join(out)}"'


def _relationship_from_name(field: str) -> str:
    if field.lower().endswith("__c"):
        return field[:-3] + "__r"
    if len(field) > 2 and field.endswith("Id"):
        return field[:-2]
    return field


def _field(describe: ObjectDescribe | None, name: str) -> FieldInfo | None:
    if describe is None:
        return None
    return next((item for item in describe.fields if item.name.lower() == name.lower()), None)


def _target(entry: FieldEntry, describe: ObjectDescribe | None, guessed: list[str]) -> str:
    lookup = entry.lookup
    if lookup is None:
        return entry.target
    info = _field(describe, entry.target)
    if info is None or info.relationship_name is None:
        guessed.append(entry.target)
        return f"{_relationship_from_name(entry.target)}:{lookup.field}"
    if info.polymorphic:
        return f"{lookup.object}:{info.relationship_name}.{lookup.field}"
    return f"{info.relationship_name}:{lookup.field}"


def left_out_words(item: LeftOut) -> str:
    """One sentence on what was left out of an ``.sdl`` file and why."""
    target = item.target or ""
    match item.code:
        case "upsert_key":
            return f"The upsert key, {target}: Data Loader asks for it when the load starts."
        case "description":
            return "The mapping's description: an .sdl file has no place for it."
        case "second_field":
            return (
                f"{target}: its column already fills another field, and an .sdl file "
                "reads one field per column."
            )
        case "clear":
            return (
                f"{target}: a blank sets it to empty. Data Loader has one setting for that, "
                "for the whole load."
            )
        case "constant_unwritable":
            return f"{target}: its constant has no letter or digit, which Data Loader can't read."
        case "user_match":
            return (
                f"{target}: its column holds users' emails, usernames or federation IDs, and "
                "Data Loader needs user IDs."
            )


def _skipped(entry: FieldEntry, columns: set[str]) -> LeftOut | None:
    """Why ``entry`` gets no line in the file, or None when it gets one."""
    if entry.match_user_by is not None:
        return LeftOut("user_match", entry.target)
    if entry.source is not None and entry.source in columns:
        return LeftOut("second_field", entry.target)
    if entry.constant is not None and not any(ch.isalnum() for ch in entry.constant):
        return LeftOut("constant_unwritable", entry.target)
    return None


def export_sdl(mapping: Mapping, describe: ObjectDescribe | None) -> SdlExport:
    """``mapping`` as the text of a Data Loader ``.sdl`` file, with what it leaves out.
    ``describe`` is the target object's describe, read only for relationship names."""
    left_out: list[LeftOut] = []
    if mapping.external_id_field is not None:
        left_out.append(LeftOut("upsert_key", mapping.external_id_field))
    if mapping.description:
        left_out.append(LeftOut("description"))
    guessed: list[str] = []
    lines: list[str] = []
    constants: dict[str, int] = {}
    columns: set[str] = set()
    for entry in mapping.fields:
        skipped = _skipped(entry, columns)
        if skipped is not None:
            left_out.append(skipped)
            continue
        if entry.clear:
            left_out.append(LeftOut("clear", entry.target))
        target = _target(entry, describe, guessed)
        if entry.source is not None:
            columns.add(entry.source)
            lines.append(f"{_key(entry.source)}={target}")
        elif entry.constant is not None:
            at = constants.get(entry.constant)
            if at is None:
                constants[entry.constant] = len(lines)
                lines.append(f"{_constant(entry.constant)}={target}")
            else:
                lines[at] += f",{target}"
    head = [
        f"# DataLoader++ mapping {mapping.mapping_id}: {mapping.object}, {mapping.operation.value}",
        "# Column on the left, Salesforce field on the right.",
    ]
    return SdlExport("\n".join(head + lines) + "\n", tuple(left_out), tuple(guessed))


__all__ = [
    "SUFFIXES",
    "ExportFormat",
    "LeftOut",
    "LeftOutCode",
    "SdlExport",
    "export_sdl",
    "left_out_words",
]
