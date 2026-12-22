"""The SOQL workbench's statement checks, scope and results (INT-025, §9.2).

``parse_select`` reads one statement without running it and refuses anything that is not
a plain read: empty text, control characters, an unclosed quote, a ``;``, text that does
not start with ``SELECT`` (so DML, SOSL ``FIND`` and Apex) and the ``FOR VIEW``,
``FOR REFERENCE`` and ``FOR UPDATE`` clauses, which change the org. Keywords are looked for
only outside quoted values, so a value can hold any text. Error messages are written here
and never quote the query: its literals can hold client data. ``fingerprint`` hashes the
query with every literal replaced, for logs; ``query_sha256`` hashes the full text, for the
export manifest.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated, ClassVar, Final, Literal, Protocol

from pydantic import Field

from dataloaderpp.core.bindings import OrgId
from dataloaderpp.core.bulk_query import MAX_SOQL_CHARS, QueryOperation
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.models import Count, Sha256, _Contract

#: Rows the workbench reads before it asks for a Bulk query job (mockup 05).
DEFAULT_ROW_CAP: Final = 50_000
MAX_ROW_CAP: Final = 1_000_000
#: Records Salesforce returns per REST query call by default.
REST_BATCH: Final = 2000
#: The Query tool's name for a Bulk 2.0 query job (board 26); row-cap texts point at it.
BULK_ACTION: Final = "Run as Bulk job"

_WORD: Final = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_OBJECT: Final = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
_NUMBER: Final = re.compile(r"(?<![A-Za-z0-9_.])[+-]?\d+(?:\.\d+)?(?![A-Za-z0-9_])")
_DATETIME: Final = re.compile(r"\d{4}-\d{2}-\d{2}(?:T[0-9:.]+(?:Z|[+-]\d{2}:\d{2})?)?")
_AGGREGATES: Final = re.compile(r"\b(COUNT_DISTINCT|COUNT|SUM|AVG|MIN|MAX)\s*\(", re.IGNORECASE)
#: A wrapper that keeps an aggregate the query's own: FORMAT(SUM(Amount)).
_AGGREGATE_WRAPPER: Final = re.compile(r"\b(?:FORMAT|convertCurrency)\s*\(\s*$", re.IGNORECASE)
_CHILD_QUERY: Final = re.compile(r"\(\s*SELECT\b", re.IGNORECASE)
_FIELDS_FUNCTION: Final = re.compile(r"\bFIELDS\s*\(", re.IGNORECASE)
_TYPEOF: Final = re.compile(r"\bTYPEOF\b", re.IGNORECASE)
#: Clauses after FROM, in the order SOQL allows them; the count keeps WHERE and WITH.
_TAIL: Final = ("GROUP BY", "HAVING", "ORDER BY", "LIMIT", "OFFSET")
#: Clauses that change the org: last-viewed dates, locks, view statistics, tracking.
_WRITES: Final = (
    "FOR VIEW",
    "FOR REFERENCE",
    "FOR UPDATE",
    "UPDATE TRACKING",
    "UPDATE VIEWSTAT",
)


class SoqlInputError(DataLoaderError):
    code: ClassVar[str] = "soql_input_invalid"


class SoqlNotAQueryError(SoqlInputError):
    code: ClassVar[str] = "soql_not_a_query"

    def __init__(self) -> None:
        super().__init__(
            "Only SELECT queries run here: no inserts, updates, deletes, searches or Apex."
        )


class SoqlWritesError(SoqlInputError):
    code: ClassVar[str] = "soql_writes"

    def __init__(self) -> None:
        super().__init__(
            "FOR VIEW, FOR REFERENCE, FOR UPDATE, UPDATE TRACKING and UPDATE VIEWSTAT change "
            "the org, so they don't run here."
        )


class SoqlRefusedError(DataLoaderError):
    """Salesforce refused the query; ``error_code`` is its code, such as MALFORMED_QUERY."""

    code: ClassVar[str] = "soql_refused"

    def __init__(self, status: int, error_code: str | None) -> None:
        detail = f" (error code {error_code})" if error_code else ""
        super().__init__(f"Salesforce refused the query with HTTP {status}{detail}.")
        self.status = status
        self.error_code = error_code


class SoqlAccessDeniedError(DataLoaderError):
    code: ClassVar[str] = "soql_access_denied"


class SoqlResponseInvalidError(DataLoaderError):
    code: ClassVar[str] = "soql_response_invalid"


class SoqlBulkUnsupportedError(SoqlInputError):
    """A query a Bulk 2.0 query job can't run (INT-123); raised before any job exists."""

    code: ClassVar[str] = "soql_bulk_unsupported"


class SoqlRowCapError(DataLoaderError):
    code: ClassVar[str] = "soql_row_cap"

    def __init__(self, cap: int) -> None:
        super().__init__(
            f"The result has more than {cap:,} rows, the workbench's cap, so it isn't kept "
            f"whole. Read every row as a Bulk query job: {BULK_ACTION} in the Query tool, "
            "or dlpp query --bulk."
        )
        self.cap = cap


class SoqlCancelledError(DataLoaderError):
    code: ClassVar[str] = "soql_cancelled"

    def __init__(self) -> None:
        super().__init__("The query was cancelled; nothing was kept.")


@dataclass(frozen=True, slots=True)
class SoqlStatement:
    """One SELECT, read but not run. ``fields`` are the select list's items as typed."""

    text: str
    object_name: str
    fields: tuple[str, ...]
    filtered: bool
    limit: int | None
    aggregate: bool
    #: Where the FROM object ends, and where the clauses the count drops begin.
    _object_end: int
    _tail_start: int
    #: ORDER BY stands after the object (INT-123: it stops a Bulk job splitting into chunks).
    ordered: bool = False


def _mask(text: str) -> str:
    """``text`` with every character inside a quoted value replaced by ``x``, quotes kept,
    so keyword searches see only the query's structure. An unclosed quote is refused."""
    out: list[str] = []
    in_value = False
    escaped = False
    for char in text:
        if in_value:
            if escaped:
                escaped = False
                out.append("x")
            elif char == "\\":
                escaped = True
                out.append("x")
            elif char == "'":
                in_value = False
                out.append("'")
            else:
                out.append("x")
        else:
            if char == "'":
                in_value = True
            out.append(char)
    if in_value:
        raise SoqlInputError("A quoted value has no closing quote.")
    return "".join(out)


def _depths(masked: str) -> list[int]:
    depth = 0
    found: list[int] = []
    for char in masked:
        if char == "(":
            depth += 1
        found.append(depth)
        if char == ")":
            depth = max(0, depth - 1)
    return found


def _own_aggregates(select_list: str) -> Iterator[re.Match[str]]:
    """The aggregates the query itself computes: at depth 0, or directly inside FORMAT( or
    convertCurrency( at depth 0 (0.4.0 review). One in a child query is the child's."""
    inner = _depths(select_list)
    for match in _AGGREGATES.finditer(select_list):
        depth = inner[match.start()]
        if depth == 0:
            yield match
        elif depth == 1:
            wrapper = _AGGREGATE_WRAPPER.search(select_list, 0, match.start())
            if wrapper is not None and inner[wrapper.start()] == 0:
                yield match


def _keyword(masked: str, depths: list[int], word: str, start: int = 0) -> int:
    """Where ``word`` (one or two words) first stands at depth 0 from ``start``, or -1."""
    parts = word.split()
    pattern = re.compile(r"\b" + r"\s+".join(parts) + r"\b", re.IGNORECASE)
    for match in pattern.finditer(masked, start):
        if depths[match.start()] == 0:
            return match.start()
    return -1


def _split_fields(text: str, masked: str, depths: list[int]) -> tuple[str, ...]:
    pieces: list[str] = []
    begin = 0
    for index, char in enumerate(masked):
        if char == "," and depths[index] == 0:
            pieces.append(text[begin:index])
            begin = index + 1
    pieces.append(text[begin:])
    return tuple(" ".join(piece.split()) for piece in pieces)


def _clean(text: str) -> str:
    """``text`` trimmed, or a ``SoqlInputError`` for empty, too long or control text."""
    if not isinstance(text, str) or not text.strip():
        raise SoqlInputError("Type a SELECT query.")
    if len(text) > MAX_SOQL_CHARS:
        raise SoqlInputError(f"A query holds at most {MAX_SOQL_CHARS:,} characters.")
    if any(ord(char) < 32 and char not in "\t\n\r" for char in text):
        raise SoqlInputError("The query holds a control character.")
    return text.strip()


def _read_only(text: str) -> tuple[int, str, list[int]]:
    """Where SELECT ends, the masked text and its depths, or a refusal for anything but
    one read-only SELECT."""
    first = _WORD.match(text)
    if first is None or first.group(0).upper() != "SELECT":
        raise SoqlNotAQueryError
    masked = _mask(text)
    if ";" in masked:
        raise SoqlInputError("Run one query at a time, without a ;.")
    depths = _depths(masked)
    if any(_keyword(masked, depths, clause) >= 0 for clause in _WRITES):
        raise SoqlWritesError
    return first.end(), masked, depths


def parse_select(text: str) -> SoqlStatement:
    """Read ``text`` as one read-only SELECT, or raise a ``SoqlInputError``."""
    text = _clean(text)
    start, masked, depths = _read_only(text)
    from_at = _keyword(masked, depths, "FROM", start)
    if from_at < 0:
        raise SoqlInputError("A query needs FROM and an object, as in SELECT Id FROM Account.")
    fields = _split_fields(text[start:from_at], masked[start:from_at], depths[start:from_at])
    if not all(fields):
        raise SoqlInputError("List at least one field between SELECT and FROM, comma-separated.")
    after = from_at + len("FROM")
    gap = len(masked[after:]) - len(masked[after:].lstrip())
    name = _OBJECT.match(masked, after + gap)
    if gap == 0 or name is None:
        raise SoqlInputError("FROM needs an object API name that starts with a letter.")
    object_end = name.end()
    tails = [at for clause in _TAIL if (at := _keyword(masked, depths, clause, object_end)) >= 0]
    tail_start = min(tails) if tails else len(text)
    limit: int | None = None
    limit_at = _keyword(masked, depths, "LIMIT", object_end)
    if limit_at >= 0:
        value = re.match(r"LIMIT\s+(\d{1,9})\b", masked[limit_at:], re.IGNORECASE)
        if value is None:
            raise SoqlInputError("LIMIT takes a whole number of rows.")
        limit = int(value.group(1))
    grouped = _keyword(masked, depths, "GROUP BY", object_end) >= 0
    select_list = masked[start:from_at]
    counted = any(True for _ in _own_aggregates(select_list))
    return SoqlStatement(
        text=text,
        object_name=name.group(0),
        fields=fields,
        filtered=_keyword(masked, depths, "WHERE", object_end) >= 0,
        limit=limit,
        aggregate=grouped or counted,
        _object_end=object_end,
        _tail_start=tail_start,
        ordered=_keyword(masked, depths, "ORDER BY", object_end) >= 0,
    )


def _spoken(names: list[str]) -> str:
    if len(names) == 1:
        return names[0]
    return f"{', '.join(names[:-1])} or {names[-1]}"


def bulk_refusal(text: str, compound_fields: frozenset[str] = frozenset()) -> str | None:
    """Why a Bulk 2.0 query job can't run ``text``, or none when it can (INT-123). The
    checks see the query's structure only, never a quoted value. ``compound_fields`` are
    the FROM object's address and location fields, casefolded, from its describe. A text
    that isn't a valid SELECT raises ``SoqlInputError`` as ``parse_select`` does."""
    statement = parse_select(text)
    text = statement.text
    start, masked, depths = _read_only(text)
    from_at = _keyword(masked, depths, "FROM", start)
    select_list = masked[start:from_at]
    names: list[str] = []
    if _keyword(masked, depths, "GROUP BY", statement._object_end) >= 0:
        names.append("GROUP BY")
    for match in _own_aggregates(select_list):
        if (name := f"{match.group(1).upper()}()") not in names:
            names.append(name)
    if _keyword(masked, depths, "OFFSET", statement._object_end) >= 0:
        names.append("OFFSET")
    if _TYPEOF.search(select_list):
        names.append("TYPEOF")
    if _FIELDS_FUNCTION.search(select_list):
        names.append("FIELDS()")
    if _CHILD_QUERY.search(select_list):
        names.append("a child subquery")
    compound = [field for field in statement.fields if field.casefold() in compound_fields]
    if compound:
        names.append(f"address or location fields such as {compound[0]}")
    if not names:
        return None
    parts = (
        " List the parts instead, such as BillingStreet and BillingCity, or Latitude__s."
        if compound
        else ""
    )
    return f"Bulk queries don't support {_spoken(names)}, so no job was created.{parts}"


def check_bulk(text: str, compound_fields: frozenset[str] = frozenset()) -> SoqlStatement:
    """``text`` read as a SELECT a Bulk query job can run, or ``SoqlBulkUnsupportedError``
    naming every reason it can't (INT-123). Runs before any job is created."""
    reason = bulk_refusal(text, compound_fields)
    if reason is not None:
        raise SoqlBulkUnsupportedError(reason)
    return parse_select(text)


def without_order_by(text: str) -> str:
    """``text`` with its ORDER BY clause taken out, up to LIMIT, OFFSET or the end; the
    rest kept exactly (board 26's Remove ORDER BY)."""
    statement = parse_select(text)
    text = statement.text
    _start, masked, depths = _read_only(text)
    at = _keyword(masked, depths, "ORDER BY", statement._object_end)
    if at < 0:
        return text
    ends = [e for clause in ("LIMIT", "OFFSET") if (e := _keyword(masked, depths, clause, at)) >= 0]
    end = min(ends) if ends else len(text)
    head, tail = text[:at].rstrip(), text[end:].strip()
    return f"{head} {tail}" if tail else head


def _squash(text: str) -> str:
    """``text`` trimmed, with each run of spaces and line breaks outside quoted values made
    one space; quoted values are kept exactly."""
    masked = _mask(text)
    out: list[str] = []
    for char, shown in zip(text, masked, strict=True):
        if shown.isspace():
            if out and out[-1] != " ":
                out.append(" ")
        else:
            out.append(char)
    return "".join(out).strip()


def count_soql(statement: SoqlStatement) -> str | None:
    """The ``SELECT COUNT()`` that previews ``statement``'s rows, with the same FROM, WHERE
    and WITH; none for an aggregate query, whose row count isn't known before it runs."""
    if statement.aggregate:
        return None
    rest = _squash(statement.text[statement._object_end : statement._tail_start])
    count = f"SELECT COUNT() FROM {statement.object_name}"  # noqa: S608 - SOQL, name checked
    return f"{count} {rest}" if rest else count


def fingerprint(text: str) -> str:
    """16 hex characters that name the query's shape: literals become ``?`` first, so two
    queries that differ only in values share a fingerprint. Safe for logs."""
    try:
        masked = _mask(text)
    except SoqlInputError:
        masked = text.split("'", 1)[0]
    shape = re.sub(r"'x*'", "?", masked)
    shape = _DATETIME.sub("?", shape)
    shape = _NUMBER.sub("?", shape)
    shape = " ".join(shape.split()).upper()
    return hashlib.sha256(shape.encode("utf-8")).hexdigest()[:16]


def query_sha256(text: str) -> str:
    """The full query's SHA-256, for the export manifest."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class QueryScope(_Contract):
    """What a query will read, shown before it runs (§9.2)."""

    object_name: str
    fields: tuple[str, ...]
    filtered: bool
    operation: QueryOperation
    expected_rows: Count | None = None
    limit: Count | None = None
    org_id: OrgId
    api_version: str

    @property
    def calls(self) -> int:
        """The count call plus one call per batch of rows, at least one."""
        rows = self.expected_rows or 0
        return 1 + max(1, math.ceil(rows / REST_BATCH))

    def rows_text(self) -> str:
        if self.expected_rows is None:
            return "row count not known before running"
        return f"about {self.expected_rows:,} row{'s' if self.expected_rows != 1 else ''}"

    def operation_text(self) -> str:
        if self.operation is QueryOperation.QUERY_ALL:
            return "includes deleted and archived records"
        return "live records only"


class SoqlPage(_Contract):
    """One page of flattened records: text values, none for null."""

    columns: tuple[str, ...]
    rows: tuple[tuple[str | None, ...], ...]
    total_size: Count


class QuerySource(_Contract):
    """Where an exported table came from; written into the export manifest."""

    kind: Literal["soql"] = "soql"
    org_id: OrgId
    api_version: str
    operation: QueryOperation
    query_sha256: Sha256


@dataclass(frozen=True, slots=True)
class QueryResult:
    """A run's rows, up to the row cap. ``capped`` says more rows were left unread."""

    columns: tuple[str, ...]
    rows: tuple[tuple[str | None, ...], ...]
    total_size: int
    capped: bool
    operation: QueryOperation
    query_sha256: str
    fingerprint: str
    seconds: float


class SoqlReader(Protocol):
    def count(self, soql: str, operation: QueryOperation) -> int: ...
    def pages(self, soql: str, operation: QueryOperation) -> Iterator[SoqlPage]: ...


RowCap = Annotated[int, Field(ge=1, le=MAX_ROW_CAP)]

__all__ = [
    "BULK_ACTION",
    "DEFAULT_ROW_CAP",
    "MAX_ROW_CAP",
    "MAX_SOQL_CHARS",
    "REST_BATCH",
    "QueryResult",
    "QueryScope",
    "QuerySource",
    "RowCap",
    "SoqlAccessDeniedError",
    "SoqlBulkUnsupportedError",
    "SoqlCancelledError",
    "SoqlInputError",
    "SoqlNotAQueryError",
    "SoqlPage",
    "SoqlReader",
    "SoqlRefusedError",
    "SoqlResponseInvalidError",
    "SoqlRowCapError",
    "SoqlStatement",
    "SoqlWritesError",
    "bulk_refusal",
    "check_bulk",
    "count_soql",
    "fingerprint",
    "parse_select",
    "query_sha256",
    "without_order_by",
]
