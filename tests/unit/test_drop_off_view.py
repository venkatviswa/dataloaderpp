"""INT-133: the "Where rows went" tab's words and numbers (boards 37 and 38)."""

from __future__ import annotations

import pytest

from dataloaderpp.core.drop_off import Drop, DropOffTrace, DropReason, Stage, StageStep, build_trace
from dataloaderpp.ui.drop_off_view import (
    ACCOUNTED,
    GAP,
    UNEXPLAINED,
    DropAction,
    drop_off_view,
)

ART = "art_" + "a" * 32


def _step(stage: Stage, rows_in: int, rows_out: int, *drops: Drop) -> StageStep:
    return StageStep(stage=stage, rows_in=rows_in, rows_out=rows_out, drops=drops)


def _board() -> DropOffTrace:
    """Board 37's sample: 50,000 read, 49,100 committed."""
    return build_trace(
        ART,
        [
            _step(Stage.IMPORT, 50_000, 49_988, Drop(reason=DropReason.MALFORMED, rows=12)),
            _step(
                Stage.PREPARE,
                49_988,
                49_800,
                Drop(reason=DropReason.DEDUPLICATED, rows=140),
                Drop(reason=DropReason.FILTERED, rows=48),
            ),
            _step(
                Stage.VALIDATE,
                49_800,
                49_500,
                Drop(
                    reason=DropReason.BLOCKED,
                    rows=90,
                    code="picklist_value_invalid",
                    field="Industry",
                ),
                Drop(reason=DropReason.BLOCKED, rows=210, code="bad_email", field="Email"),
            ),
            _step(
                Stage.LOAD,
                49_500,
                49_100,
                Drop(reason=DropReason.FAILED, rows=250, code="DUPLICATE_VALUE", field="Email"),
                Drop(
                    reason=DropReason.FAILED, rows=130, code="REQUIRED_FIELD_MISSING", field="Name"
                ),
                Drop(reason=DropReason.UNPROCESSED, rows=20),
            ),
        ],
        job_id="job_" + "b" * 32,
    )


def test_the_board_sample_reads_as_drawn() -> None:
    view = drop_off_view(_board())
    assert view.headline == "50,000 rows at the start, 49,100 committed"
    assert view.accounted
    assert view.chip == ACCOUNTED
    assert view.loaded
    assert [(b.label, b.rows_text, b.dropped_text) for b in view.strip] == [
        ("Read", "50,000", ""),
        ("Import", "49,988", "\u221212"),
        ("Prepare", "49,800", "\u2212188"),
        ("Validate", "49,500", "\u2212300"),
        ("Load", "49,100", "\u2212400"),
    ]
    assert view.strip[-1].caption == "committed"
    assert view.groups_heading == "Where the 900 rows that didn't reach Salesforce went"
    assert view.scale_note == "Bars compare these groups with each other, longest = 250 rows"
    assert [g.heading for g in view.groups] == [
        "Import \u00b7 12 rows",
        "Prepare \u00b7 188 rows",
        "Validate \u00b7 300 rows",
        "Load \u00b7 400 rows",
    ]


def test_each_group_is_largest_first_with_its_bar_and_place() -> None:
    validate, load = drop_off_view(_board()).groups[2:]
    assert [line.text for line in validate.lines] == [
        "Blocked: bad_email on Email",
        "Blocked: picklist_value_invalid on Industry",
    ]
    assert {line.action for line in validate.lines} == {DropAction.VALIDATE}
    assert [line.share for line in load.lines] == pytest.approx([1.0, 0.52, 0.08])
    assert [line.action for line in load.lines] == [
        DropAction.ADVISOR,
        DropAction.ADVISOR,
        DropAction.RETRY,
    ]
    assert load.lines[2].text == "Never processed by Salesforce"


def test_rows_not_kept_say_so() -> None:
    imported, prepare = drop_off_view(_board()).groups[:2]
    assert imported.lines[0].kept == "Counted at import"
    assert [(line.action, line.kept) for line in prepare.lines] == [
        (DropAction.NONE, "Not kept"),
        (DropAction.NONE, "Not kept"),
    ]


def test_unexplained_rows_replace_the_check() -> None:
    trace = build_trace(
        ART,
        [
            _step(Stage.IMPORT, 100, 100),
            _step(Stage.PREPARE, 100, 80, Drop(reason=DropReason.DEDUPLICATED, rows=8)),
            _step(Stage.VALIDATE, 78, 78),
        ],
        notes=("One step left no record.",),
    )
    view = drop_off_view(trace)
    assert not view.accounted
    assert view.chip == "14 rows unexplained"
    assert not view.loaded
    assert view.headline == "100 rows at the start, 78 so far"
    assert view.groups_heading == "Where the 22 rows that left so far went"
    prepare, between = view.groups
    assert prepare.lines[-1].text == UNEXPLAINED
    assert prepare.lines[-1].unexplained
    assert between.lines[0].text == GAP
    assert between.rows == 2
    assert view.notes == ("One step left no record.",)


def test_a_trace_not_starting_at_an_import_starts_at_its_table() -> None:
    trace = build_trace(ART, [_step(Stage.VALIDATE, 400, 400), _step(Stage.LOAD, 400, 400)])
    view = drop_off_view(trace)
    assert (view.strip[0].label, view.strip[0].caption) == ("Start", "rows in the first table")
    assert view.groups == ()
    assert view.scale_note == "No rows left along the way."
    assert view.headline == "400 rows at the start, 400 committed"


def test_a_stage_that_dropped_nothing_shows_no_minus() -> None:
    trace = build_trace(
        ART,
        [
            _step(Stage.IMPORT, 5, 5),
            _step(Stage.LOAD, 5, 3, Drop(reason=DropReason.FAILED, rows=2)),
        ],
    )
    assert [b.dropped_text for b in drop_off_view(trace).strip] == ["", "", "\u22122"]
