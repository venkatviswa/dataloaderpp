"""INT-036, ENC-06, §18.2: the job journal holds IDs, states, reasons and counts only. No
record value from a result file reaches state.sqlite, the log or an error message."""

import io
import logging
from pathlib import Path

from dataloaderpp.core.journal import (
    JobAlreadySubmittedError,
    JobConflictError,
    JobNotFoundError,
    JobRecordInvalidError,
    ResultKind,
    ResultNotCollectingError,
)
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.infrastructure.workspace import STATE_FILE
from tests.unit.test_job_service import JobSetup

VALUES = ("Zelda Quartermaine", "zelda@example.invalid", "555-0199", "001000000000777AAA")
RESULT = (
    b"sf__Id,sf__Error,Name,Email,Phone\n"
    b"001000000000777AAA,DUPLICATE_VALUE,Zelda Quartermaine,zelda@example.invalid,555-0199\n"
)


def test_no_value_in_state_or_log(tmp_path: Path) -> None:
    stream = io.StringIO()
    logger = logging.getLogger("test.journal.values")
    configure_logging(stream, Redactor(), logger=logger)
    setup = JobSetup(tmp_path, logger)
    try:
        job_id = setup.collecting()
        setup.step("store_result", job_id, ResultKind.FAILURE, RESULT, rows=1)
        setup.step("finish", job_id, succeeded=1, failed=1, unprocessed=0)
        setup.jobs.recover(setup.workspace.id, active_client=setup.client.id)
        state = (Path(setup.workspace.folder) / STATE_FILE).read_bytes()
    finally:
        setup.close()
    for value in VALUES:
        assert value.encode() not in state
        assert value not in stream.getvalue()


def test_error_messages_quote_nothing() -> None:
    for error in (
        JobAlreadySubmittedError(),
        JobConflictError(),
        JobNotFoundError(),
        JobRecordInvalidError(),
        ResultNotCollectingError(),
    ):
        text = str(error)
        assert text.endswith(".")
        assert error.code.startswith("job_")
        for value in VALUES:
            assert value not in text
