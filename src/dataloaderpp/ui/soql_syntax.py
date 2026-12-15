"""SOQL tokens for the workbench's editor (INT-060, EXP-02, GUI-01).

Qt-free: which spans of a query the editor colors (keywords, strings, numbers and date
literals) and which words it offers to complete. Completion offers only SOQL's own words
and the objects and fields the page has already read; it never asks the org for more.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Final


class TokenKind(StrEnum):
    KEYWORD = "keyword"
    STRING = "string"
    NUMBER = "number"
    DATE = "date"


@dataclass(frozen=True, slots=True)
class Token:
    """One colored span: where it starts in the text, how long it is and what it is."""

    start: int
    length: int
    kind: TokenKind


#: SOQL's reserved words and functions, in capitals (SOQL ignores their case).
KEYWORDS: Final = frozenset(
    {
        "SELECT", "FROM", "WHERE", "AND", "OR", "NOT", "IN", "LIKE", "INCLUDES",
        "EXCLUDES", "ORDER", "BY", "ASC", "DESC", "NULLS", "FIRST", "LAST", "LIMIT",
        "OFFSET", "GROUP", "HAVING", "ROLLUP", "CUBE", "TYPEOF", "WHEN", "THEN", "ELSE",
        "END", "USING", "SCOPE", "WITH", "SECURITY_ENFORCED", "USER_MODE", "SYSTEM_MODE",
        "FOR", "VIEW", "REFERENCE", "UPDATE", "TRACKING", "VIEWSTAT", "NULL", "TRUE",
        "FALSE", "COUNT", "COUNT_DISTINCT", "SUM", "AVG", "MIN", "MAX", "FORMAT",
        "TOLABEL", "CONVERTCURRENCY", "CALENDAR_MONTH", "CALENDAR_QUARTER", "CALENDAR_YEAR",
        "DAY_IN_MONTH", "DAY_IN_WEEK", "DAY_IN_YEAR", "DAY_ONLY", "FISCAL_MONTH",
        "FISCAL_QUARTER", "FISCAL_YEAR", "HOUR_IN_DAY", "WEEK_IN_MONTH", "WEEK_IN_YEAR",
        "GROUPING", "FIELDS", "ALL", "STANDARD", "CUSTOM",
    }
)  # fmt: skip

#: Relative dates that stand alone, like ``TODAY``.
_DATES: Final = frozenset(
    {
        "YESTERDAY", "TODAY", "TOMORROW", "LAST_WEEK", "THIS_WEEK", "NEXT_WEEK",
        "LAST_MONTH", "THIS_MONTH", "NEXT_MONTH", "LAST_90_DAYS", "NEXT_90_DAYS",
        "THIS_QUARTER", "LAST_QUARTER", "NEXT_QUARTER", "THIS_YEAR", "LAST_YEAR",
        "NEXT_YEAR", "THIS_FISCAL_QUARTER", "LAST_FISCAL_QUARTER", "NEXT_FISCAL_QUARTER",
        "THIS_FISCAL_YEAR", "LAST_FISCAL_YEAR", "NEXT_FISCAL_YEAR",
    }
)  # fmt: skip

#: Relative dates that take a number after a colon, like ``LAST_N_DAYS:30``.
_N_DATES: Final = frozenset(
    {
        "LAST_N_DAYS", "NEXT_N_DAYS", "N_DAYS_AGO", "LAST_N_WEEKS", "NEXT_N_WEEKS",
        "N_WEEKS_AGO", "LAST_N_MONTHS", "NEXT_N_MONTHS", "N_MONTHS_AGO",
        "LAST_N_QUARTERS", "NEXT_N_QUARTERS", "N_QUARTERS_AGO", "LAST_N_YEARS",
        "NEXT_N_YEARS", "N_YEARS_AGO", "LAST_N_FISCAL_QUARTERS", "NEXT_N_FISCAL_QUARTERS",
        "N_FISCAL_QUARTERS_AGO", "LAST_N_FISCAL_YEARS", "NEXT_N_FISCAL_YEARS",
        "N_FISCAL_YEARS_AGO",
    }
)  # fmt: skip

_WORD: Final = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_N_SUFFIX: Final = re.compile(r":\d+")
_DATETIME: Final = re.compile(
    r"\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?)?(?![\w-])"
)
_NUMBER: Final = re.compile(r"\d+(?:\.\d+)?(?![\w])")


def _string_end(text: str, start: int) -> int:
    """Where the string opened at ``start`` ends: after its closing quote, or at the end
    of the text when it is still open. A backslash escapes the next character."""
    index = start + 1
    while index < len(text):
        char = text[index]
        if char == "\\":
            index += 2
            continue
        if char == "'":
            return index + 1
        index += 1
    return len(text)


def _word(text: str, index: int) -> tuple[Token | None, int]:
    """The word at ``index``: a date literal, a keyword or a plain name (no token)."""
    word = _WORD.match(text, index)
    if word is None:
        return None, index + 1
    end = word.end()
    upper = word.group().upper()
    suffix = _N_SUFFIX.match(text, end)
    if upper in _N_DATES and suffix is not None:
        return Token(index, suffix.end() - index, TokenKind.DATE), suffix.end()
    if upper in _DATES:
        return Token(index, end - index, TokenKind.DATE), end
    if upper in KEYWORDS:
        return Token(index, end - index, TokenKind.KEYWORD), end
    return None, end


def _digits(text: str, index: int) -> tuple[Token | None, int]:
    """The number or date at ``index``; digits that run into letters are not a number."""
    stamp = _DATETIME.match(text, index)
    if stamp is not None:
        return Token(index, stamp.end() - index, TokenKind.DATE), stamp.end()
    number = _NUMBER.match(text, index)
    if number is not None:
        return Token(index, number.end() - index, TokenKind.NUMBER), number.end()
    end = index
    while end < len(text) and (text[end].isalnum() or text[end] == "_"):
        end += 1
    return None, end


def tokens(text: str) -> tuple[Token, ...]:
    """The colored spans of ``text``, in order. Anything else (field and object names,
    operators) stays in the editor's plain text color."""
    found: list[Token] = []
    index = 0
    while index < len(text):
        char = text[index]
        token: Token | None = None
        if char == "'":
            end = _string_end(text, index)
            token = Token(index, end - index, TokenKind.STRING)
        elif char.isalpha() or char == "_":
            token, end = _word(text, index)
        elif char.isdigit():
            token, end = _digits(text, index)
        else:
            end = index + 1
        if token is not None:
            found.append(token)
        index = end
    return tuple(found)


def completions(
    prefix: str, *, objects: tuple[str, ...], fields: tuple[str, ...]
) -> tuple[str, ...]:
    """The words that start with ``prefix``, case ignored: fields read so far first, then
    objects, then SOQL's keywords, each once. An empty prefix offers nothing."""
    wanted = prefix.casefold()
    if not wanted:
        return ()
    seen: set[str] = set()
    offered: list[str] = []
    for word in (*fields, *objects, *sorted(KEYWORDS)):
        key = word.casefold()
        if key.startswith(wanted) and key not in seen:
            seen.add(key)
            offered.append(word)
    return tuple(offered)


__all__ = ["KEYWORDS", "Token", "TokenKind", "completions", "tokens"]
