"""Guess a CSV's delimiter from its first lines (INT-051, EXP-01).

At most ``GUESS_SAMPLE_BYTES`` are read and at most ``GUESS_MAX_RECORDS`` records split. The
pick is the first candidate, in order of preference, that splits every record checked into
the same number of fields, two or more. Failing that, the candidate whose most common field
count (two or more) covers the most records, marked not consistent; failing that, comma.
Nothing read leaves this module: the result holds the delimiter and counts only.
"""

from __future__ import annotations

import codecs
import csv
import io
from collections import Counter
from pathlib import Path
from typing import Final

from dataloaderpp.core.imports import (
    DELIMITER_CANDIDATES,
    GUESS_MAX_RECORDS,
    GUESS_SAMPLE_BYTES,
    CsvEncodingError,
    DelimiterGuess,
)

_CODEC: Final = {
    "utf-8": "utf-8-sig",
    "utf-16": "utf-16",
    "cp1252": "cp1252",
    "latin-1": "latin-1",
}
_LINE_BREAKS: Final = ("\r\n", "\n", "\r")


def _sample(source: Path, encoding: str) -> str:
    """The first ``GUESS_SAMPLE_BYTES`` decoded; when the file is longer, the text after the
    last line break is dropped, so no record is cut short. A character cut at the boundary is
    held back by the incremental decoder, never reported as an encoding error."""
    with source.open("rb") as raw:
        data = raw.read(GUESS_SAMPLE_BYTES + 1)
    truncated = len(data) > GUESS_SAMPLE_BYTES
    decoder = codecs.getincrementaldecoder(_CODEC[encoding])()
    try:
        text = decoder.decode(data[:GUESS_SAMPLE_BYTES], final=not truncated)
    except UnicodeDecodeError:
        raise CsvEncodingError(encoding) from None
    if truncated:
        cut = max(text.rfind(mark) for mark in _LINE_BREAKS)
        text = text[: cut + 1] if cut >= 0 else ""
    return text


_SPLITS: Final = 2


def _field_counts(text: str, delimiter: str, quote: str) -> list[int]:
    """Fields per non-blank record, for at most ``GUESS_MAX_RECORDS`` records."""
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, quotechar=quote)
    counts: list[int] = []
    try:
        for record in reader:
            if record:
                counts.append(len(record))
                if len(counts) == GUESS_MAX_RECORDS:
                    break
    except csv.Error:  # pragma: no cover - the default dialect is lenient; kept as a guard
        pass
    return counts


def guess_delimiter(source: Path, *, encoding: str, quote: str) -> DelimiterGuess:
    """Pick a delimiter for ``source`` read with ``encoding`` and ``quote``."""
    text = _sample(source, encoding)
    candidates = [c for c in DELIMITER_CANDIDATES if c != quote]
    split = {c: _field_counts(text, c, quote) for c in candidates}
    for candidate in candidates:
        counts = split[candidate]
        if counts and len(set(counts)) == 1 and counts[0] >= _SPLITS:
            return DelimiterGuess(delimiter=candidate, consistent=True, records_checked=len(counts))
    best: tuple[int, str] | None = None
    for candidate in candidates:
        covered = max((n for k, n in Counter(split[candidate]).items() if k >= _SPLITS), default=0)
        if covered and (best is None or covered > best[0]):
            best = (covered, candidate)
    if best is not None:
        return DelimiterGuess(
            delimiter=best[1], consistent=False, records_checked=len(split[best[1]])
        )
    first = candidates[0]
    return DelimiterGuess(delimiter=first, consistent=True, records_checked=len(split[first]))
