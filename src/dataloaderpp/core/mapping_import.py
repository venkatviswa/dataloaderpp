"""Mapping import contracts (INT-029, VAL-09, VAL-10).

A Data Loader ``.sdl`` file or an Excel mapping sheet becomes an ordinary mapping file
(INT-026). Nothing is guessed: a line or row the import cannot read is left out and
reported as a code and its line number, and the result is checked like any other mapping.
Constants and column names can be record values or name a client, so problems, errors and
logs never quote the file.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping as AbcMapping
from enum import StrEnum
from typing import Annotated, ClassVar, Final, Literal, Self, get_args

from pydantic import Field, ValidationError, model_validator

from dataloaderpp.core.errors import ContractError, DataLoaderError, FieldProblem, parse_contract
from dataloaderpp.core.mapping import MAX_ENTRIES, FieldEntry, Mapping, Operation
from dataloaderpp.core.models import Count, _Contract
from dataloaderpp.core.recipes import Slug, _no_constant, _no_duplicate_keys
from dataloaderpp.core.schema import ApiName

TEMPLATE_HEADERS: Final = (
    "Source Column",
    "Target Object",
    "Target Field",
    "Transform",
    "Constant",
    "Lookup/Translation Key",
    "Notes",
)
#: The header map's key for each template header, in template order.
HEADER_KEYS: Final = (
    "source_column",
    "target_object",
    "target_field",
    "transform",
    "constant",
    "lookup_key",
    "notes",
)
MAX_HEADER_MAP_BYTES: Final = 64 * 1024
_SLUG_CHARS: Final = re.compile(r"[^a-z0-9-]")
_SLUG_LENGTH: Final = 64

ProblemCode = Literal[
    "line_invalid",
    "name_invalid",
    "columns_to_many_fields",
    "relationship_unresolved",
    "constant_invalid",
    "constant_not_allowed",
    "entry_invalid",
    "source_and_constant",
    "no_source",
    "no_target",
    "transform_not_imported",
    "lookup_key_invalid",
]
IMPORT_PROBLEM_CODES: Final = frozenset(get_args(ProblemCode))


class Direction(StrEnum):
    """Which side of an ``.sdl`` line is the source: Data Loader import files have the
    source on the left, export files on the right."""

    IMPORT = "import"
    EXPORT = "export"


class ImportProblem(_Contract):
    """A line or row that was left out: what was wrong and where, never its text."""

    code: ProblemCode
    line: int = Field(ge=1)


class ImportOptions(_Contract):
    """What the file does not say: the mapping's ID, object, operation and upsert key."""

    mapping_id: Slug
    object: ApiName
    operation: Operation
    external_id_field: ApiName | None = None
    direction: Direction = Direction.IMPORT

    @model_validator(mode="after")
    def _upsert_key(self) -> Self:
        if self.operation is Operation.UPSERT and self.external_id_field is None:
            raise ValueError("upsert needs external_id_field")
        if self.operation is not Operation.UPSERT and self.external_id_field is not None:
            raise ValueError("external_id_field is for upsert only")
        return self


class MappingImport(_Contract):
    """The imported mapping (None when no entry could be imported), the problems in line
    order and the number of sheet rows skipped because they were for another object."""

    mapping: Mapping | None
    problems: tuple[ImportProblem, ...] = ()
    skipped_rows: Count = 0


Header = Annotated[str, Field(min_length=1, max_length=255)]


def header_key(text: str) -> str:
    """How headers are compared: trimmed, inner runs of spaces made one, case ignored."""
    return " ".join(text.split()).casefold()


class HeaderMap(_Contract):
    """The sheet's own header for each template header it names (VAL-10). Saved by the
    user once and passed again for every sheet in that layout."""

    source_column: Header | None = None
    target_object: Header | None = None
    target_field: Header | None = None
    transform: Header | None = None
    constant: Header | None = None
    lookup_key: Header | None = None
    notes: Header | None = None

    @model_validator(mode="after")
    def _distinct(self) -> Self:
        named = [header_key(value) for value in self.names().values()]
        if "" in named or len(set(named)) != len(named):
            raise ValueError("each header can stand for one template header only")
        return self

    def names(self) -> dict[str, str]:
        """The template headers it names, by key."""
        return {key: value for key in HEADER_KEYS if (value := getattr(self, key)) is not None}


def _not_json() -> ContractError:
    return ContractError("HeaderMap", (FieldProblem(loc=(), type="json_invalid"),))


def parse_header_map(text: str | bytes) -> HeaderMap:
    """A header map from its JSON file; repeated keys, unknown keys and anything over
    ``MAX_HEADER_MAP_BYTES`` are refused."""
    raw = text.encode("utf-8") if isinstance(text, str) else text
    if len(raw) > MAX_HEADER_MAP_BYTES:
        raise ContractError("HeaderMap", (FieldProblem(loc=(), type="too_large"),))
    try:
        data = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_no_duplicate_keys,
            parse_constant=_no_constant,
        )
    except ValueError, UnicodeDecodeError:
        raise _not_json() from None
    if not isinstance(data, dict):
        raise _not_json()
    return parse_contract(HeaderMap, data)


def default_mapping_id(object_name: str, operation: Operation) -> str:
    """``account-insert`` for Account and insert: the object in lower case with
    underscores as hyphens, cut so that the whole ID fits a slug."""
    suffix = f"-{operation.value}"
    stem = _SLUG_CHARS.sub("-", object_name.lower().replace("_", "-"))
    return stem[: _SLUG_LENGTH - len(suffix)] + suffix


def entry(line: int, values: AbcMapping[str, object]) -> FieldEntry | ImportProblem:
    """A mapping entry, or ``entry_invalid`` when the mapping contract refuses it."""
    try:
        return FieldEntry.model_validate(values)
    except ValidationError:
        return ImportProblem(code="entry_invalid", line=line)


def assemble(
    options: ImportOptions,
    entries: list[FieldEntry],
    problems: list[ImportProblem],
    skipped_rows: int = 0,
) -> MappingImport:
    """The import result: the mapping (None with no entry), problems in line order."""
    if len(entries) > MAX_ENTRIES:
        raise MappingImportTooLargeError
    mapping = None
    if entries:
        mapping = Mapping.model_validate(
            {
                "mapping_id": options.mapping_id,
                "object": options.object,
                "operation": options.operation,
                "external_id_field": options.external_id_field,
                "fields": entries,
            }
        )
    ordered = tuple(sorted(problems, key=lambda problem: problem.line))
    return MappingImport(mapping=mapping, problems=ordered, skipped_rows=skipped_rows)


class MappingHeadersMissingError(DataLoaderError):
    code: ClassVar[str] = "mapping_headers_missing"

    def __init__(self) -> None:
        super().__init__(
            "The sheet needs a Target Field header and a Source Column or Constant header, "
            "each matched once, under the template's names or the header map's."
        )


class MappingImportTooLargeError(DataLoaderError):
    code: ClassVar[str] = "mapping_import_too_large"

    def __init__(self) -> None:
        super().__init__(f"A mapping can hold at most {MAX_ENTRIES} entries.")


class MappingOutExistsError(DataLoaderError):
    code: ClassVar[str] = "mapping_out_exists"

    def __init__(self) -> None:
        super().__init__("The output file already exists; nothing was written.")


__all__ = [
    "HEADER_KEYS",
    "IMPORT_PROBLEM_CODES",
    "MAX_HEADER_MAP_BYTES",
    "TEMPLATE_HEADERS",
    "Direction",
    "HeaderMap",
    "ImportOptions",
    "ImportProblem",
    "MappingHeadersMissingError",
    "MappingImport",
    "MappingImportTooLargeError",
    "MappingOutExistsError",
    "ProblemCode",
    "assemble",
    "default_mapping_id",
    "entry",
    "header_key",
    "parse_header_map",
]
