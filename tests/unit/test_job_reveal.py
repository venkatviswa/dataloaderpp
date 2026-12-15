"""INT-042: Reveal reads the chosen rows' values from the plan's table on this computer
only, and its log line carries the job ID and a row count, never a value (§11.3, GUI-04)."""

import io
import json
import logging
from collections.abc import Iterator
from pathlib import Path

import pytest

import tests.plan_setup as plan_setup
from dataloaderpp.application.jobs import RevealedRows
from dataloaderpp.core.journal import JobApi
from dataloaderpp.core.reconcile import ReconcileNotEndedError
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.engines.retry import read_rows
from tests.unit.test_collections_run import committed, failed, rolled_back
from tests.unit.test_reconcile_service import FIVE, Setup


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Setup]:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    made = Setup(tmp_path)
    yield made
    made.close()


def _mixed(setup: Setup) -> str:
    return setup.collections_job(
        (committed(1), committed(2)), (failed(3), rolled_back(4)), (committed(5),)
    )


def test_reveal_returns_the_chosen_rows_values(setup: Setup) -> None:
    job_id = _mixed(setup)
    shown = setup.reconciler.reveal(
        setup.workspace.id, job_id, (3, 4), active_client=setup.client.id
    )
    assert isinstance(shown, RevealedRows)
    assert shown.columns == ("Name", "Phone")
    assert shown.rows == ((3, ("Cy", "555-0102")), (4, ("Di", "555-0103")))
    assert shown.more == 0


def test_reveal_stops_at_the_limit_and_counts_the_rest(setup: Setup) -> None:
    job_id = _mixed(setup)
    shown = setup.reconciler.reveal(
        setup.workspace.id, job_id, (1, 2, 3, 4, 5), limit=2, active_client=setup.client.id
    )
    assert [row for row, _ in shown.rows] == [1, 2]
    assert shown.more == 3


def test_reveal_logs_the_count_and_never_a_value(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    stream = io.StringIO()
    logger = logging.getLogger("test.reveal")
    configure_logging(stream, Redactor(), logger=logger)
    made = Setup(tmp_path, logger)
    try:
        job_id = _mixed(made)
        made.reconciler.reveal(made.workspace.id, job_id, (3, 4), active_client=made.client.id)
    finally:
        made.close()
    text = stream.getvalue()
    lines = [json.loads(line) for line in text.splitlines()]
    revealed = [line for line in lines if line["event"] == "reconcile.revealed"]
    assert revealed
    assert revealed[-1]["fields"]["job_id"] == job_id
    assert revealed[-1]["fields"]["rows"] == 2
    for value in ("Cy", "Di", "555-0102", "555-0103"):
        assert value not in text


def test_a_job_that_has_not_ended_cannot_be_revealed(setup: Setup) -> None:
    job_id = setup.start(JobApi.REST_COLLECTIONS)
    with pytest.raises(ReconcileNotEndedError):
        setup.reconciler.reveal(setup.workspace.id, job_id, (1,), active_client=setup.client.id)


def test_read_rows_leaves_out_the_row_number_column(setup: Setup) -> None:
    path = setup.workspaces.artifact_path(
        setup.workspace.id, setup.table.id, active_client=setup.client.id
    )
    columns, rows, more = read_rows(path, (5, 2), limit=10)
    assert columns == ("Name", "Phone")
    assert rows == ((2, ("Bob", "555-0101")), (5, ("Ed", "555-0104")))
    assert more == 0
