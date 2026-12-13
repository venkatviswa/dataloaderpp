"""INT-005: the redactor and the JSON log formatter withhold secrets and values by default."""

import enum
import io
import json
import logging
from collections.abc import Iterator
from typing import Any

import pytest

from dataloaderpp.core.errors import InvalidTransitionError
from dataloaderpp.core.redaction import (
    REDACTED,
    RedactingFormatter,
    Redactor,
    Safe,
    configure_logging,
    log_event,
)


class Colour(enum.StrEnum):
    BLUE = "blue"


class Opaque(enum.Enum):
    THING = ("Canary Person",)


@pytest.fixture
def stream_logger() -> Iterator[tuple[logging.Logger, io.StringIO, Redactor]]:
    stream = io.StringIO()
    redactor = Redactor()
    logger = logging.Logger("dataloaderpp.test_redaction")
    # Outside the logging tree, so pytest's own unredacted capture handlers never see it.
    handler = configure_logging(stream, redactor, level=logging.DEBUG, logger=logger)
    try:
        yield logger, stream, redactor
    finally:
        logger.removeHandler(handler)


def _lines(stream: io.StringIO) -> list[dict[str, Any]]:
    return [json.loads(line) for line in stream.getvalue().splitlines()]


def test_registered_secret_is_scrubbed() -> None:
    redactor = Redactor()
    redactor.register("CanarySecretValue42")
    assert redactor.scrub("token=CanarySecretValue42 end") == f"token={REDACTED} end"


def test_longest_registered_secret_wins() -> None:
    redactor = Redactor()
    redactor.register("CanaryAB")
    redactor.register("CanaryABCDEF")
    assert redactor.scrub("x CanaryABCDEF y") == f"x {REDACTED} y"


def test_short_secret_is_refused() -> None:
    with pytest.raises(ValueError, match="at least 6"):
        Redactor().register("abc")


@pytest.mark.parametrize(
    "text",
    [
        "Authorization: Bearer abc.def-ghi_123",
        "authorization=OAuth 00D5g00000ABCDE!AQ0AQxyz",
        "sid 00D5g00000ABCDE!AQ0AQxyz.more",
        "jwt eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJ4In0.c2lnbmF0dXJl",
        "access_token=abcdef123456",
        '"refresh_token": "abcdef123456"',
        "client_secret: abcdef123456",
        "password=hunter2hunter2",
        "?code_verifier=abcdefghijklmnop",
    ],
)
def test_patterns_are_scrubbed(text: str) -> None:
    scrubbed = Redactor().scrub(text)
    assert REDACTED in scrubbed
    for secret in (
        "abc.def-ghi_123",
        "AQ0AQxyz",
        "c2lnbmF0dXJl",
        "abcdef123456",
        "hunter2hunter2",
        "abcdefghijklmnop",
    ):
        assert secret not in scrubbed


def test_plain_text_is_left_alone() -> None:
    assert Redactor().scrub("Loaded 3 rows into Account") == "Loaded 3 rows into Account"


def test_safe_is_a_string() -> None:
    assert Safe("Account") == "Account"
    assert isinstance(Safe("Account"), str)


def test_string_arguments_are_redacted(
    stream_logger: tuple[logging.Logger, io.StringIO, Redactor],
) -> None:
    logger, stream, _ = stream_logger
    logger.info("loaded %s rows for %s as %s, %s", 3, "Canary Person", Colour.BLUE, Safe("Account"))
    (line,) = _lines(stream)
    assert line["event"] == f"loaded 3 rows for {REDACTED} as blue, Account"
    assert line["level"] == "INFO"
    assert line["logger"] == "dataloaderpp.test_redaction"
    assert line["ts"].endswith("Z")


def test_mapping_arguments_are_redacted(
    stream_logger: tuple[logging.Logger, io.StringIO, Redactor],
) -> None:
    logger, stream, _ = stream_logger
    logger.info("%(n)s rows, %(who)s", {"n": 2, "who": "Canary Person"})
    assert _lines(stream)[0]["event"] == f"2 rows, {REDACTED}"


def test_non_string_message_is_redacted(
    stream_logger: tuple[logging.Logger, io.StringIO, Redactor],
) -> None:
    logger, stream, _ = stream_logger
    logger.info({"name": "Canary Person"})
    assert _lines(stream)[0]["event"] == REDACTED


def test_bad_format_withholds_arguments(
    stream_logger: tuple[logging.Logger, io.StringIO, Redactor],
) -> None:
    logger, stream, _ = stream_logger
    logger.info("two %s %s", 1)
    assert _lines(stream)[0]["event"] == "two %s %s [arguments withheld]"


def test_registered_secret_in_message_and_safe_is_scrubbed(
    stream_logger: tuple[logging.Logger, io.StringIO, Redactor],
) -> None:
    logger, stream, redactor = stream_logger
    redactor.register("CanarySecretValue42")
    logger.info("got CanarySecretValue42 and %s", Safe("x CanarySecretValue42"))
    assert "CanarySecretValue42" not in stream.getvalue()


def test_fields_keep_only_safe_types(
    stream_logger: tuple[logging.Logger, io.StringIO, Redactor],
) -> None:
    logger, stream, _ = stream_logger
    log_event(
        logger,
        logging.INFO,
        "job moved",
        state="Running",
        colour=Colour.BLUE,
        operation=Colour.BLUE,
        rows=7,
        ratio=0.5,
        done=True,
        missing=None,
        plan_id="plan_" + "a" * 32,
        remote_job_id="7505g00000ABCDE",
        name="Canary Person",
        object=Safe("Account"),
        values=["Canary Person"],
        access_token=12345,
        api_key=Safe("x"),
        opaque=Opaque.THING,
    )
    (line,) = _lines(stream)
    assert line["event"] == "job moved"
    assert line["fields"] == {
        "state": REDACTED,
        "colour": "blue",
        "operation": "blue",
        "rows": 7,
        "ratio": 0.5,
        "done": True,
        "missing": None,
        "plan_id": "plan_" + "a" * 32,
        "remote_job_id": REDACTED,
        "name": REDACTED,
        "object": "Account",
        "values": REDACTED,
        "access_token": REDACTED,
        "api_key": REDACTED,
        "opaque": REDACTED,
    }


def test_exception_shows_type_and_frames_only(
    stream_logger: tuple[logging.Logger, io.StringIO, Redactor],
) -> None:
    logger, stream, _ = stream_logger

    def fail() -> None:
        try:
            raise KeyError("Canary Person")
        except KeyError as inner:
            raise RuntimeError("boom with Canary Person") from inner

    try:
        fail()
    except RuntimeError:
        logger.exception("step failed")
    text = stream.getvalue()
    assert "Canary Person" not in text
    error = _lines(stream)[0]["error"]
    assert error["type"] == "builtins.RuntimeError"
    assert error["causes"] == ["builtins.KeyError"]
    assert "code" not in error
    assert any(frame.endswith(":fail:" + frame.rsplit(":", 1)[1]) for frame in error["frames"])


def test_dataloader_error_shows_code_and_message(
    stream_logger: tuple[logging.Logger, io.StringIO, Redactor],
) -> None:
    logger, stream, _ = stream_logger
    try:
        raise InvalidTransitionError("Draft", "Running")
    except InvalidTransitionError:
        logger.exception("refused")
    error = _lines(stream)[0]["error"]
    assert error["code"] == "job_transition_invalid"
    assert "Draft" in error["message"]


def test_formatter_without_exception_has_no_error_block() -> None:
    record = logging.LogRecord("x", logging.WARNING, __file__, 1, "plain", None, None)
    line = json.loads(RedactingFormatter(Redactor()).format(record))
    assert "error" not in line
    assert line["fields"] == {}


def test_configure_logging_defaults_to_root_logger() -> None:
    stream = io.StringIO()
    root = logging.getLogger()
    handler = configure_logging(stream, Redactor())
    try:
        assert handler in root.handlers
        assert isinstance(handler.formatter, RedactingFormatter)
    finally:
        root.removeHandler(handler)
