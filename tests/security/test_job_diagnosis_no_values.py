"""INT-124, ENC-06: Salesforce's job-level error message can quote a field value, so it is
kept only as a restricted file in the workspace. It never reaches the workspace state, the
log or the offline CLI's output; only numbers and fixed words about the run do."""

import io
from pathlib import Path

from dataloaderpp.application.jobs import BulkIngestRun
from dataloaderpp.connectors.salesforce.bulk_ingest import BulkIngestClient
from dataloaderpp.connectors.salesforce.schema.client import HttpReply
from dataloaderpp.core.bulk_ingest import IngestPolicy
from dataloaderpp.infrastructure.workspace import STATE_FILE
from dataloaderpp.infrastructure.workspace.store import ARTIFACTS
from tests.security.test_bulk_ingest_no_values import (
    SUCCESS,
    TARGET,
    UPLOAD,
    VALUES,
    Http,
    _job,
    stream_setup,  # noqa: F401 - the fixture
)
from tests.unit.test_bulk_ingest_run import RunSetup

MESSAGE = f"InvalidBatch : Failed to process row with Email {VALUES[1]} and name {VALUES[0]}"


def test_the_message_stays_in_a_restricted_file(
    stream_setup: tuple[io.StringIO, RunSetup],  # noqa: F811 - the fixture
) -> None:
    stream, setup = stream_setup
    http = Http(
        _job("Open"),
        HttpReply(201, b""),
        _job("UploadComplete"),
        _job(
            "Failed",
            numberRecordsProcessed=5,
            numberRecordsFailed=0,
            errorMessage=MESSAGE,
            retries=3,
            totalProcessingTime=900,
            apexProcessingTime=100,
        ),
        HttpReply(200, SUCCESS),
        HttpReply(200, b'"sf__Id","sf__Error",LastName,Email,Phone\n'),
        HttpReply(200, b"LastName,Email,Phone\n" + b"a,b,c\n"),
    )
    run = BulkIngestRun(
        setup.jobs,
        setup.plans,
        BulkIngestClient(http, "62.0"),
        policy=IngestPolicy(first_poll_seconds=1, max_poll_seconds=1),
        sleep=lambda seconds: None,
        logger=setup.logger,
    )
    job_id = setup.start()
    run.run(setup.workspace.id, job_id, TARGET, UPLOAD, active_client=setup.client.id)
    state = (Path(setup.workspace.folder) / STATE_FILE).read_bytes()
    for value in VALUES[:2]:
        assert value.encode() not in state
        assert value not in stream.getvalue()
    assert b"InvalidBatch" not in state
    diagnosis = setup.jobs.diagnosis(setup.workspace.id, job_id, active_client=setup.client.id)
    assert diagnosis is not None
    assert diagnosis.retries == 3
    assert diagnosis.message_artifact_id is not None
    kept = Path(setup.workspace.folder) / ARTIFACTS / diagnosis.message_artifact_id
    assert VALUES[1] in kept.read_text("utf-8")
