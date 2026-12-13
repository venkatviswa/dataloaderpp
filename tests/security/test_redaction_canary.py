"""Safety test: planted values never reach a log line, stdout or stderr (CLI-08, AC-17).

Never weakened. Each planted value from `_planted.py` is logged every way the app could
log it by mistake: in the message, as an argument, as a structured field, inside an
exception, inside a Pydantic error and inside a string marked `Safe`. None may appear in
the log stream, stdout or stderr. Add a value to `_planted.py` to widen the canary.

A record value typed straight into a message string, or wrapped in `Safe`, is an author
mistake the redactor cannot recognise; the lint gate blocks the first (ruff `G` rules) and
review blocks the second. Secrets are scrubbed even there, so those two ways are tried
for secrets only.
"""

import io
import logging
import sys
import tomllib
from collections.abc import Iterator
from pathlib import Path

import pytest

from dataloaderpp.core.errors import ContractError, parse_contract
from dataloaderpp.core.models import Artifact
from dataloaderpp.core.redaction import Redactor, Safe, configure_logging, log_event
from tests.security._planted import PATTERN_SECRETS, PLANTED, RECORD_VALUES, REGISTERED_SECRETS


@pytest.fixture
def canary_logs() -> Iterator[tuple[logging.Logger, io.StringIO, Redactor]]:
    redactor = Redactor()
    for secret in REGISTERED_SECRETS:
        redactor.register(secret)
    log_stream = io.StringIO()
    logger = logging.Logger("dataloaderpp.canary")
    # A logger outside the logging tree: pytest's own capture handlers, which print records
    # unredacted, never reach it, so the test sees only what the app's handlers write.
    to_file = configure_logging(log_stream, redactor, level=logging.DEBUG, logger=logger)
    try:
        yield logger, log_stream, redactor
    finally:
        logger.removeHandler(to_file)


SECRETS = REGISTERED_SECRETS + PATTERN_SECRETS


def _log_every_way(logger: logging.Logger, value: str) -> None:
    if value in SECRETS:
        logger.info("value " + value)  # noqa: G003 - the mistake this canary exists to catch
        logger.debug("value %s", Safe("prefix " + value))
        log_event(logger, logging.INFO, "event", object=Safe(value))
    logger.warning("value %s", value)
    logger.info("value %(v)s", {"v": value})
    log_event(logger, logging.INFO, "event", name=value, token=value, state=value, plan_id=value)
    try:
        raise ValueError(value)
    except ValueError:
        logger.exception("failed")
    try:
        parse_contract(Artifact, {"sha256": value, value: value})
    except ContractError:
        logger.exception("contract failed")


@pytest.mark.parametrize("value", PLANTED)
def test_planted_value_never_logged(
    canary_logs: tuple[logging.Logger, io.StringIO, Redactor],
    capsys: pytest.CaptureFixture[str],
    value: str,
) -> None:
    logger, log_stream, redactor = canary_logs
    # Attached here, not in the fixture: pytest swaps sys.stderr between setup and call.
    to_stderr = configure_logging(sys.stderr, redactor, level=logging.DEBUG, logger=logger)
    try:
        _log_every_way(logger, value)
    finally:
        logger.removeHandler(to_stderr)
    out, err = capsys.readouterr()
    logged = log_stream.getvalue()
    assert logged, "the canary logged nothing, so it proves nothing"
    assert err, "the stderr handler wrote nothing"
    assert value not in logged
    assert value not in out
    assert value not in err


@pytest.mark.parametrize("value", PLANTED)
def test_failed_log_write_does_not_repeat_the_record(
    canary_logs: tuple[logging.Logger, io.StringIO, Redactor],
    capsys: pytest.CaptureFixture[str],
    value: str,
) -> None:
    logger, _, redactor = canary_logs
    closed = io.StringIO()
    closed.close()
    broken = configure_logging(closed, redactor, level=logging.DEBUG, logger=logger)
    try:
        logger.info("value " + value)  # noqa: G003 - the mistake this canary exists to catch
        logger.warning("value %s", value)
    finally:
        logger.removeHandler(broken)
    out, err = capsys.readouterr()
    assert "could not be written" in err
    assert value not in out
    assert value not in err


def test_lint_blocks_building_log_messages_from_values() -> None:
    config = tomllib.loads(
        (Path(__file__).parents[2] / "pyproject.toml").read_text(encoding="utf-8")
    )
    assert "G" in config["tool"]["ruff"]["lint"]["select"]


def test_planted_list_covers_every_kind() -> None:
    assert REGISTERED_SECRETS
    assert PATTERN_SECRETS
    assert RECORD_VALUES
    assert len(set(PLANTED)) == len(PLANTED)
