"""INT-150: the Waterfall and Reasons views of "Where rows went" (boards 47 to 49)."""

from __future__ import annotations

from dataloaderpp.core.drop_off import Drop, DropOffTrace, DropReason, Stage, StageStep, build_trace
from dataloaderpp.ui.drop_off_chart import ticks
from dataloaderpp.ui.drop_off_view import DropAction, drop_off_view

ART = "art_" + "a" * 32


def _step(stage: Stage, rows_in: int, rows_out: int, *drops: Drop) -> StageStep:
    return StageStep(stage=stage, rows_in=rows_in, rows_out=rows_out, drops=drops)


def _board() -> DropOffTrace:
    """Board 47's sample: 100,000 read, 98,200 committed."""
    return build_trace(
        ART,
        [
            _step(Stage.IMPORT, 100_000, 99_988, Drop(reason=DropReason.MALFORMED, rows=12)),
            _step(
                Stage.PREPARE,
                99_988,
                99_600,
                Drop(reason=DropReason.DEDUPLICATED, rows=280),
                Drop(reason=DropReason.FILTERED, rows=108),
            ),
            _step(
                Stage.VALIDATE,
                99_600,
                99_000,
                Drop(reason=DropReason.BLOCKED, rows=420, code="bad_email", field="Email"),
                Drop(
                    reason=DropReason.BLOCKED,
                    rows=180,
                    code="picklist_value_invalid",
                    field="Industry",
                ),
            ),
            _step(
                Stage.LOAD,
                99_000,
                98_200,
                Drop(reason=DropReason.FAILED, rows=500, code="DUPLICATE_VALUE", field="Email"),
                Drop(
                    reason=DropReason.FAILED, rows=260, code="REQUIRED_FIELD_MISSING", field="Name"
                ),
                Drop(reason=DropReason.UNPROCESSED, rows=40),
            ),
        ],
        job_id="job_" + "b" * 32,
    )


def test_the_waterfall_counts_only_the_rows_lost() -> None:
    view = drop_off_view(_board())
    assert view.lost == 1_800
    assert [(c.label, c.caption, c.lost_before, c.lost, c.total) for c in view.waterfall] == [
        ("Read", "lines in the file", 0, 0, 100_000),
        ("Import", "99,988 left", 0, 12, None),
        ("Prepare", "99,600 left", 12, 388, None),
        ("Validate", "99,000 left", 400, 600, None),
        ("Load", "98,200 left", 1_000, 800, None),
        ("Committed", "in Salesforce", 1_800, 0, 98_200),
    ]
    assert [c.danger for c in view.waterfall] == [False, False, False, False, True, False]
    assert [c.lost_text for c in view.waterfall[1:5]] == [
        "\u221212",
        "\u2212388",
        "\u2212600",
        "\u2212800",
    ]
    assert [c.group for c in view.waterfall] == [None, 0, 1, 2, 3, None]


def test_the_waterfall_reads_aloud_with_every_count() -> None:
    spoken = drop_off_view(_board()).waterfall_spoken
    assert spoken.startswith("Rows lost by stage. Read: 100,000 lines in the file.")
    assert "Import lost 12, 99,988 left." in spoken
    assert spoken.endswith("Committed: 98,200 in Salesforce.")


def test_the_axis_marks_end_at_the_rows_lost() -> None:
    assert ticks(1_800) == (0, 500, 1_000, 1_500, 1_800)
    assert ticks(22) == (0, 10, 22)
    assert ticks(9) == (0, 5, 9)
    assert ticks(0) == (0,)
    assert ticks(1) == (0, 1)


def test_reasons_rank_every_group_across_stages() -> None:
    view = drop_off_view(_board())
    assert view.reasons_heading == "Why 1,800 rows didn't reach Salesforce, largest first"
    assert view.reasons_scale == (
        "8 reasons \u00b7 bars compare reasons with each other, longest = 500 rows, "
        "not a share of the 100,000"
    )
    assert [(r.rank, r.line.rows, r.stage) for r in view.reasons] == [
        (1, 500, "Load"),
        (2, 420, "Validate"),
        (3, 280, "Prepare"),
        (4, 260, "Load"),
        (5, 180, "Validate"),
        (6, 108, "Prepare"),
        (7, 40, "Load"),
        (8, 12, "Import"),
    ]
    assert view.reasons[0].where == "Review in Advisor"
    assert view.reasons[2].where == "Not kept"
    assert view.reasons[6].line.action is DropAction.RETRY


def test_each_reason_reads_as_one_sentence() -> None:
    first = drop_off_view(_board()).reasons[0]
    assert first.spoken == (
        "500 rows, Failed at Salesforce: DUPLICATE_VALUE on Email, Load stage, Review in Advisor"
    )


def test_ties_keep_stage_order() -> None:
    trace = build_trace(
        ART,
        [
            _step(Stage.IMPORT, 30, 20, Drop(reason=DropReason.MALFORMED, rows=10)),
            _step(Stage.PREPARE, 20, 10, Drop(reason=DropReason.FILTERED, rows=10)),
        ],
    )
    assert [r.stage for r in drop_off_view(trace).reasons] == ["Import", "Prepare"]


def test_the_stages_read_as_one_line_above_reasons() -> None:
    assert drop_off_view(_board()).stage_line == (
        "100,000 read   \u221212 99,988 Import   \u2212388 99,600 Prepare   "
        "\u2212600 99,000 Validate   \u2212800 98,200 committed"
    )


def test_before_the_load_ends_the_last_column_is_so_far() -> None:
    trace = build_trace(
        ART,
        [
            _step(Stage.IMPORT, 100, 100),
            _step(Stage.PREPARE, 100, 90, Drop(reason=DropReason.DEDUPLICATED, rows=10)),
        ],
    )
    view = drop_off_view(trace)
    assert (view.waterfall[-1].label, view.waterfall[-1].caption) == ("So far", "not loaded yet")
    assert view.reasons_heading == "Why 10 rows left so far, largest first"
    assert view.stage_line.endswith("\u221210 90 Prepare")


def test_with_no_rows_lost_there_are_no_reasons() -> None:
    trace = build_trace(ART, [_step(Stage.VALIDATE, 40, 40), _step(Stage.LOAD, 40, 40)])
    view = drop_off_view(trace)
    assert view.lost == 0
    assert view.reasons == ()
    assert view.waterfall[0].label == "Start"
