"""INT-133: a drop-off trace accounts for every row, stage by stage."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from dataloaderpp.core.drop_off import (
    Drop,
    DropReason,
    Stage,
    StageStep,
    build_trace,
    load_step,
)
from dataloaderpp.core.reconcile import Reconciliation, RowError, RowOutcome, RowResult

ART = "art_" + "a" * 32
QUAR = "art_" + "b" * 32
REC_ID = "001000000000001AAA"


def _step(stage: Stage, rows_in: int, rows_out: int, *drops: Drop) -> StageStep:
    return StageStep(stage=stage, rows_in=rows_in, rows_out=rows_out, drops=drops)


def test_consecutive_steps_of_one_stage_add_up() -> None:
    trace = build_trace(
        ART,
        [
            _step(Stage.IMPORT, 105, 100, Drop(reason=DropReason.MALFORMED, rows=5)),
            _step(
                Stage.PREPARE,
                100,
                90,
                Drop(reason=DropReason.QUARANTINED, rows=4, artifact_ids=(QUAR,)),
                Drop(reason=DropReason.DEDUPLICATED, rows=6),
            ),
            _step(Stage.PREPARE, 90, 88, Drop(reason=DropReason.DEDUPLICATED, rows=2)),
        ],
    )
    assert [s.stage for s in trace.stages] == [Stage.IMPORT, Stage.PREPARE]
    prepare = trace.stages[1]
    assert (prepare.rows_in, prepare.rows_out) == (100, 88)
    assert {(d.reason, d.rows) for d in prepare.drops} == {
        (DropReason.QUARANTINED, 4),
        (DropReason.DEDUPLICATED, 8),
    }
    assert trace.rows_start == 105
    assert trace.rows_end == 88
    assert trace.accounted


def test_rows_that_no_record_explains_are_unexplained() -> None:
    trace = build_trace(
        ART, [_step(Stage.VALIDATE, 50, 40, Drop(reason=DropReason.BLOCKED, rows=7))]
    )
    assert trace.stages[0].unexplained == 3
    assert not trace.accounted


def test_a_gap_between_stages_is_unexplained() -> None:
    # A table changed outside the recorded steps: the next stage starts with fewer rows.
    trace = build_trace(
        ART,
        [_step(Stage.IMPORT, 10, 10), _step(Stage.PREPARE, 8, 8)],
    )
    assert trace.gaps == 2
    assert not trace.accounted


def test_drop_codes_hold_no_value() -> None:
    with pytest.raises(ValidationError):
        Drop(reason=DropReason.BLOCKED, rows=1, code="Acme Ltd")
    with pytest.raises(ValidationError):
        Drop(reason=DropReason.FAILED, rows=1, field="not a field name")
    with pytest.raises(ValidationError):
        Drop(reason=DropReason.FAILED, rows=0)


def test_load_step_from_a_reconciliation() -> None:
    rec = Reconciliation(
        rows=(
            RowResult(row=1, outcome=RowOutcome.COMMITTED, record_id=REC_ID),
            RowResult(row=2, outcome=RowOutcome.COMMITTED, record_id=REC_ID),
            RowResult(
                row=3,
                outcome=RowOutcome.FAILED,
                errors=(RowError(code="REQUIRED_FIELD_MISSING", fields=("Name",)),),
            ),
            RowResult(
                row=4,
                outcome=RowOutcome.FAILED,
                errors=(RowError(code="REQUIRED_FIELD_MISSING", fields=("Name",)),),
            ),
            RowResult(row=5, outcome=RowOutcome.UNPROCESSED),
            RowResult(row=6, outcome=RowOutcome.UNKNOWN),
        )
    )
    step = load_step(rec)
    assert (step.stage, step.rows_in, step.rows_out) == (Stage.LOAD, 6, 2)
    found = {(d.reason, d.code, d.field, d.rows) for d in step.drops}
    assert found == {
        (DropReason.FAILED, "REQUIRED_FIELD_MISSING", "Name", 2),
        (DropReason.UNPROCESSED, None, None, 1),
        (DropReason.UNKNOWN, None, None, 1),
    }
    assert step.unexplained == 0


def test_a_stage_can_come_back() -> None:
    # A recipe run on a table kept from a validation run.
    trace = build_trace(
        ART,
        [
            _step(Stage.VALIDATE, 5, 4, Drop(reason=DropReason.BLOCKED, rows=1, code="bad_email")),
            _step(Stage.PREPARE, 4, 4),
        ],
    )
    assert [s.stage for s in trace.stages] == [Stage.VALIDATE, Stage.PREPARE]
    assert trace.accounted


def test_a_trace_needs_a_step() -> None:
    with pytest.raises(ValueError, match="at least one"):
        build_trace(ART, [])
