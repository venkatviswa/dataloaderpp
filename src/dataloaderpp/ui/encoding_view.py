"""The CSV encodings the app offers, and a few lines of a file as each reads them (INT-085).

Qt-free, so the rules are tested without a window. The list is the one `dlpp import
--encoding` reads (``core.preferences.Encoding``), in the same order.
"""

from __future__ import annotations

import codecs
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from dataloaderpp.core.preferences import Encoding


@dataclass(frozen=True, slots=True)
class EncodingChoice:
    encoding: Encoding
    label: str


CHOICES: Final = (
    EncodingChoice(Encoding.UTF8, "UTF-8"),
    EncodingChoice(Encoding.UTF16, "UTF-16"),
    EncodingChoice(Encoding.CP1252, "Windows (cp1252)"),
    EncodingChoice(Encoding.LATIN1, "Latin-1 (ISO-8859-1)"),
)

# A CSV that isn't UTF-8 is most often one Excel saved on Windows.
FIRST_PICK: Final = Encoding.CP1252

PREVIEW_LINES: Final = 6
_PREVIEW_BYTES: Final = 16 * 1024


def preview(path: Path, encoding: Encoding) -> str:
    """The first lines of ``path`` read as ``encoding``. A byte the encoding can't read
    shows as the replacement character, so the picker never fails on a wrong choice."""
    with path.open("rb") as raw:
        data = raw.read(_PREVIEW_BYTES)
    decoder = codecs.getincrementaldecoder(encoding.value)(errors="replace")
    text = decoder.decode(data, final=False).removeprefix("﻿")
    return "\n".join(text.splitlines()[:PREVIEW_LINES])
