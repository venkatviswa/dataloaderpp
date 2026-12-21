"""INT-131: the Advisor's failure review groups by error code and field names only.
Salesforce's message text can quote record values, so neither a value nor the message
reaches the review, its exports, the kept past-failure summaries in the workspace state,
the advice that warns from them, or the log."""

import logging
from pathlib import Path

import pytest

import tests.plan_setup as plan_setup
import tests.unit.test_reconcile_service as reconcile_setup
from dataloaderpp.application.advisor import AdvisorService
from dataloaderpp.core.advisor import parse_scenario
from dataloaderpp.core.failure_review import (
    render_review_json,
    render_review_markdown,
    render_review_text,
    warning_text,
)
from dataloaderpp.infrastructure.workspace import STATE_FILE
from tests.unit.test_failure_review import Review
from tests.unit.test_reconcile_service import BULK_TARGET, BULK_UPLOAD, FIVE

#: Made-up values the failure message quotes; the upload holds them as row 4.
QUOTED = ("N4", "n4@x.invalid")
MESSAGE = "invalid email address: n4@x.invalid for N4"
FAILED = (
    b'"sf__Id","sf__Error",LastName,Email\n'
    b'"","INVALID_EMAIL_ADDRESS:' + MESSAGE.encode() + b':Email --",N4,n4@x.invalid\n'
)


def test_no_value_or_message_leaves_the_result_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    monkeypatch.setattr(reconcile_setup, "BULK_FAILED", FAILED)
    caplog.set_level(logging.DEBUG)
    setup = Review(tmp_path, on=True)
    try:
        job_id = setup.bulk_job()
        review = setup.service.review(
            setup.workspace.id,
            job_id,
            target=BULK_TARGET,
            upload=BULK_UPLOAD,
            active_client=setup.client.id,
        )
        codes = {group.code for group in review.groups}
        assert "INVALID_EMAIL_ADDRESS" in codes
        assert any(group.field == "Email" for group in review.groups)
        past = setup.summaries.for_workspace(setup.workspace.id, active_client=setup.client.id)
        assert past, "the summary is kept while the setting is on"
        scenario = parse_scenario(
            b'{"objects": [{"name": "Contact", "operation": "insert", "records": 5}]}'
        )
        advice = AdvisorService().advise(scenario, past=past)
        texts = [
            render_review_text(review),
            render_review_markdown(review),
            render_review_json(review),
            warning_text(past[0]),
            advice.model_dump_json(),
            (Path(setup.workspace.folder) / STATE_FILE).read_bytes().decode("latin-1"),
            "\n".join(f"{r.getMessage()} {r.__dict__}" for r in caplog.records),
        ]
    finally:
        setup.close()
    for text in texts:
        assert MESSAGE not in text
        assert "invalid email address" not in text
        for value in QUOTED:
            assert value not in text
