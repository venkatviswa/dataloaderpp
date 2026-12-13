"""Redaction and the JSON log formatter (INT-005, SPEC §13 Logging, CLI-08, AC-17).

Deny by default. A log line carries a string only when the author marked it ``Safe`` or
it is an ID made by ``new_id``; any other string, list or object becomes ``[REDACTED]``.
Numbers, booleans, None and enum members pass. Every string that does pass, the message
included, is scrubbed of registered secrets and known secret patterns. An exception shows
its type and frames, never its text; a ``DataLoaderError`` adds its code and author-written
message.
"""

from __future__ import annotations

import contextlib
import enum
import json
import logging
import re
import sys
import threading
import traceback
from collections.abc import Mapping
from datetime import UTC, datetime
from types import TracebackType
from typing import IO, Any

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.models import ID_PATTERN

REDACTED = "[REDACTED]"
MIN_SECRET_LENGTH = 6

_OWN_ID = re.compile(ID_PATTERN)
_SECRET_KEY = re.compile(
    r"token|secret|password|passwd|authorization|cookie|session|api_?key|private_?key|"
    r"credential|verifier|signature",
    re.IGNORECASE,
)
_KEY_VALUE = (
    r"access_token|refresh_token|id_token|client_secret|password|passwd|code_verifier|"
    r"api_?key|sid"
)
_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Authorization headers and bearer tokens.
    re.compile(r"(?i)(authorization\s*[:=]\s*)(?:bearer|oauth|basic)?\s*\S+"),
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]+"),
    # key=value, key: value and "key": "value" pairs that name a secret.
    re.compile(rf"(?i)((?:{_KEY_VALUE})\"?\s*[:=]\s*\"?)[^\s\"&,;]+"),
    # Salesforce session IDs: org ID, "!", then the session part.
    re.compile(r"()\b00D[0-9A-Za-z]{12,15}![0-9A-Za-z._-]+"),
    # JSON Web Tokens.
    re.compile(r"()\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+"),
)


class Safe(str):
    """A string the author has checked holds no record value. Secrets are still scrubbed."""

    __slots__ = ()


class Redactor:
    """Scrubs registered secrets and known secret patterns from text. Thread-safe."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._secrets: tuple[str, ...] = ()

    def register(self, secret: str) -> None:
        """Remember a secret (a token read from the keyring, say) so it is always scrubbed."""
        if len(secret) < MIN_SECRET_LENGTH:
            msg = f"A secret to redact must be at least {MIN_SECRET_LENGTH} characters."
            raise ValueError(msg)
        with self._lock:
            known = {*self._secrets, secret}
            self._secrets = tuple(sorted(known, key=len, reverse=True))

    def scrub(self, text: str) -> str:
        """Return ``text`` with every registered secret and secret pattern replaced."""
        for secret in self._secrets:
            text = text.replace(secret, REDACTED)
        for pattern in _PATTERNS:
            text = pattern.sub(lambda m: m.group(1) + REDACTED, text)
        return text


def _safe_value(value: object, redactor: Redactor) -> object:
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, enum.Enum):
        inner = value.value
        return inner if isinstance(inner, str | int | float | bool) else REDACTED
    if isinstance(value, Safe):
        return redactor.scrub(str(value))
    if isinstance(value, str) and _OWN_ID.fullmatch(value):
        return value
    return REDACTED


def _field_value(key: str, value: object, redactor: Redactor) -> object:
    if _SECRET_KEY.search(key):
        return REDACTED
    return _safe_value(value, redactor)


def _frames(tb: TracebackType | None) -> list[str]:
    return [
        f"{re.split(r'[\\/]', frame.filename)[-1]}:{frame.name}:{frame.lineno}"
        for frame in traceback.extract_tb(tb)
    ]


def _error_block(
    exc: BaseException, tb: TracebackType | None, redactor: Redactor
) -> dict[str, Any]:
    kind = type(exc)
    block: dict[str, Any] = {"type": f"{kind.__module__}.{kind.__qualname__}"}
    if isinstance(exc, DataLoaderError):
        block["code"] = exc.code
        block["message"] = redactor.scrub(exc.message)
    causes: list[str] = []
    seen: set[int] = {id(exc)}
    link = exc.__cause__ or (None if exc.__suppress_context__ else exc.__context__)
    while link is not None and id(link) not in seen:
        seen.add(id(link))
        causes.append(f"{type(link).__module__}.{type(link).__qualname__}")
        link = link.__cause__ or (None if link.__suppress_context__ else link.__context__)
    if causes:
        block["causes"] = causes
    block["frames"] = _frames(tb)
    return block


class RedactingFormatter(logging.Formatter):
    """Formats each record as one redacted JSON line."""

    def __init__(self, redactor: Redactor) -> None:
        super().__init__()
        self.redactor = redactor

    def _message(self, record: logging.LogRecord) -> str:
        if not isinstance(record.msg, str):
            return REDACTED
        template = self.redactor.scrub(record.msg)
        args = record.args
        if not args:
            return template
        safe_args: object
        if isinstance(args, Mapping):
            safe_args = {key: _safe_value(value, self.redactor) for key, value in args.items()}
        else:
            safe_args = tuple(_safe_value(value, self.redactor) for value in args)
        try:
            return template % safe_args
        except TypeError, ValueError, KeyError:
            return f"{template} [arguments withheld]"

    def format(self, record: logging.LogRecord) -> str:
        raw_fields = getattr(record, "dlpp_fields", None)
        fields = (
            {str(k): _field_value(str(k), v, self.redactor) for k, v in raw_fields.items()}
            if isinstance(raw_fields, Mapping)
            else {}
        )
        line: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC)
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "event": self._message(record),
            "fields": fields,
        }
        if record.exc_info and record.exc_info[1] is not None:
            line["error"] = _error_block(record.exc_info[1], record.exc_info[2], self.redactor)
        return json.dumps(line, ensure_ascii=False, sort_keys=False)


class RedactingStreamHandler(logging.StreamHandler[IO[str]]):
    """A stream handler whose failure report never repeats the record.

    The standard ``handleError`` prints the raw message and arguments to stderr when a
    write fails (a closed stream, a full disk), which would leak exactly what the
    formatter withheld. This one prints the error type only.
    """

    def handleError(self, record: logging.LogRecord) -> None:
        if not logging.raiseExceptions:
            return
        exc = sys.exc_info()[1]
        kind = type(exc).__name__ if exc is not None else "unknown error"
        with contextlib.suppress(Exception):
            sys.stderr.write(f"dataloaderpp: a log line could not be written ({kind}).\n")


def log_event(logger: logging.Logger, level: int, event: str, **fields: object) -> None:
    """Log ``event`` with structured fields; unsafe field values are redacted."""
    logger.log(level, event, extra={"dlpp_fields": fields})


def configure_logging(
    stream: IO[str],
    redactor: Redactor,
    *,
    level: int = logging.INFO,
    logger: logging.Logger | None = None,
) -> logging.Handler:
    """Attach a redacting JSON handler for ``stream`` to ``logger`` (the root by default)."""
    target = logger if logger is not None else logging.getLogger()
    handler = RedactingStreamHandler(stream)
    handler.setFormatter(RedactingFormatter(redactor))
    handler.setLevel(level)
    target.addHandler(handler)
    if target.level == logging.NOTSET or target.level > level:
        target.setLevel(level)
    return handler
