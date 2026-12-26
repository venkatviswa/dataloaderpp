"""The Load page's "Where rows went" tab, in words and numbers (INT-133, boards 37 and 38).

Qt-free: ``drop_off_panel.py`` draws what ``drop_off_view`` builds from a ``DropOffTrace``.
The strip holds the rows at the start and after each stage, with what each stage took away.
Under it, every group of rows that left, by stage, with a bar that compares the groups with
each other (the longest is full width), because next to the rows that went on a small drop
would not show. Counts, reasons, check and error codes and field names only, never a value.
Each group names the one place that already holds its rows, where there is one.

INT-150 (boards 47 to 49) adds two views picked with radio buttons. The Waterfall: one
column per stage on an axis that counts only the rows lost, because next to the totals a
drop of 12 in 100,000 would not show; totals are labels, never bar heights. Reasons: the
same groups ranked across stages, largest first, ties in stage order.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from dataloaderpp.core.drop_off import Drop, DropOffTrace, DropReason, Stage, StageStep

ACCOUNTED: Final = "Every row accounted for"
NO_TRACE: Final = "Where rows went shows once the job is picked."
NOTHING_LEFT: Final = "No rows left along the way."

_STAGE: Final = {
    Stage.IMPORT: "Import",
    Stage.PREPARE: "Prepare",
    Stage.VALIDATE: "Validate",
    Stage.LOAD: "Load",
}
#: What the rows a stage passed on are, under its count in the strip.
_AFTER: Final = {
    Stage.IMPORT: "rows in the table",
    Stage.PREPARE: "after the recipe",
    Stage.VALIDATE: "passed the checks",
    Stage.LOAD: "committed",
}
_REASON: Final = {
    DropReason.MALFORMED: "Malformed lines the file could not read",
    DropReason.QUARANTINED: "Set aside by the recipe",
    DropReason.SKIPPED: "Skipped: a value the recipe could not convert",
    DropReason.FILTERED: "Left out by the recipe's filter",
    DropReason.DEDUPLICATED: "Exact duplicates removed by the recipe",
    DropReason.BLOCKED: "Blocked",
    DropReason.EXCLUDED: "Left out by hand on Validate",
    DropReason.FAILED: "Failed at Salesforce",
    DropReason.ROLLED_BACK: "Rolled back at Salesforce",
    DropReason.UNPROCESSED: "Never processed by Salesforce",
    DropReason.UNKNOWN: "Outcome unknown",
}
UNEXPLAINED: Final = "No reason recorded"
GAP: Final = "Changed between stages with no record"
GAP_STAGE: Final = "Between stages"


class DropAction(StrEnum):
    """Where a group's rows already are; the page offers only these."""

    NONE = "none"
    VALIDATE = "validate"
    ADVISOR = "advisor"
    RETRY = "retry"


_ACTION: Final = {
    DropReason.BLOCKED: DropAction.VALIDATE,
    DropReason.EXCLUDED: DropAction.VALIDATE,
    DropReason.FAILED: DropAction.ADVISOR,
    DropReason.ROLLED_BACK: DropAction.ADVISOR,
    DropReason.UNPROCESSED: DropAction.RETRY,
}
ACTION_TEXT: Final = {
    DropAction.VALIDATE: "Open blocked rows",
    DropAction.ADVISOR: "Review in Advisor",
    DropAction.RETRY: "Create retry table",
}
#: What sits in place of a button when the rows are not kept, or not anywhere to open.
_KEPT: Final = {
    DropReason.MALFORMED: "Counted at import",
    DropReason.QUARANTINED: "Kept in the workspace",
    DropReason.SKIPPED: "Not kept",
    DropReason.FILTERED: "Not kept",
    DropReason.DEDUPLICATED: "Not kept",
    DropReason.UNKNOWN: "Shown on Records",
}


@dataclass(frozen=True, slots=True)
class StripBox:
    label: str
    rows: int
    caption: str
    #: Rows this stage took away from the box before it; None for the first box.
    dropped: int | None = None
    last: bool = False

    @property
    def rows_text(self) -> str:
        return f"{self.rows:,}"

    @property
    def dropped_text(self) -> str:
        return f"\u2212{self.dropped:,}" if self.dropped else ""


@dataclass(frozen=True, slots=True)
class DropLine:
    rows: int
    #: The bar's length, 0 to 1, against the largest group.
    share: float
    words: str
    code: str | None = None
    field: str | None = None
    action: DropAction = DropAction.NONE
    kept: str = ""
    unexplained: bool = False

    @property
    def rows_text(self) -> str:
        return f"{self.rows:,}"

    @property
    def text(self) -> str:
        """The reason in one line: "Blocked: bad_email on Email"."""
        if self.code is None:
            return self.words
        tail = self.code if self.field is None else f"{self.code} on {self.field}"
        return f"{self.words}: {tail}"


@dataclass(frozen=True, slots=True)
class DropGroup:
    stage: str
    rows: int
    lines: tuple[DropLine, ...]

    @property
    def heading(self) -> str:
        return f"{self.stage} \u00b7 {self.rows:,} {'row' if self.rows == 1 else 'rows'}"


@dataclass(frozen=True, slots=True)
class WaterfallColumn:
    """One column of the Waterfall: the start, a stage, or the end."""

    label: str
    caption: str
    #: Rows lost before this column, where its bar starts on the losses axis.
    lost_before: int
    #: Rows this column lost; 0 for the start and the end.
    lost: int = 0
    #: A total printed above the column (rows read, rows committed); never a bar height.
    total: int | None = None
    #: Salesforce turned these rows away (the Load stage): the danger color.
    danger: bool = False
    #: The index of this stage's group in ``DropOffView.groups``, if it has one.
    group: int | None = None

    @property
    def lost_text(self) -> str:
        return f"\u2212{self.lost:,}" if self.lost else "0"


@dataclass(frozen=True, slots=True)
class ReasonRow:
    """One line of the Reasons list: a group of rows that left, ranked across stages."""

    rank: int
    stage: str
    line: DropLine

    @property
    def where(self) -> str:
        return ACTION_TEXT.get(self.line.action, self.line.kept)

    @property
    def spoken(self) -> str:
        """The row as one sentence for screen readers (board 48)."""
        noun = "row" if self.line.rows == 1 else "rows"
        stage = self.stage.lower() if self.stage == GAP_STAGE else f"{self.stage} stage"
        parts = [f"{self.line.rows_text} {noun}", self.line.text, stage]
        if self.where:
            parts.append(self.where)
        return ", ".join(parts)


@dataclass(frozen=True, slots=True)
class DropOffView:
    headline: str
    accounted: bool
    chip: str
    strip: tuple[StripBox, ...]
    groups_heading: str
    scale_note: str
    groups: tuple[DropGroup, ...]
    notes: tuple[str, ...] = ()
    #: True once the trace has its load stage (the job has ended).
    loaded: bool = False
    #: The Waterfall (board 47): start, one column per stage, end.
    waterfall: tuple[WaterfallColumn, ...] = ()
    #: Every row lost, the Waterfall axis's full height.
    lost: int = 0
    #: Reasons (board 48): every group line ranked, largest first.
    reasons: tuple[ReasonRow, ...] = ()
    reasons_heading: str = ""
    reasons_scale: str = ""

    @property
    def stage_line(self) -> str:
        """The strip as one line above the Reasons list (board 48)."""
        if not self.strip:
            return ""
        first = self.strip[0]
        parts = [f"{first.rows_text} {first.label.lower()}"]
        for box in self.strip[1:]:
            end = "committed" if box.last and self.loaded else box.label
            drop = f"{box.dropped_text} " if box.dropped_text else ""
            parts.append(f"{drop}{box.rows_text} {end}")
        return "   ".join(parts)

    @property
    def waterfall_spoken(self) -> str:
        """The Waterfall in words: every stage and count."""
        parts = []
        for column in self.waterfall:
            if column.total is not None:
                parts.append(f"{column.label}: {column.total:,} {column.caption}")
            else:
                parts.append(f"{column.label} lost {column.lost:,}, {column.caption}")
        return "Rows lost by stage. " + ". ".join(parts) + "."


def _rows(count: int) -> str:
    return f"{count:,} {'row' if count == 1 else 'rows'}"


def _strip(trace: DropOffTrace) -> tuple[StripBox, ...]:
    first = trace.stages[0]
    if first.stage is Stage.IMPORT:
        boxes = [StripBox("Read", first.rows_in, "lines in the file")]
    else:
        boxes = [StripBox("Start", first.rows_in, "rows in the first table")]
    for index, stage in enumerate(trace.stages):
        boxes.append(
            StripBox(
                _STAGE[stage.stage],
                stage.rows_out,
                _AFTER[stage.stage],
                dropped=stage.rows_in - stage.rows_out,
                last=index == len(trace.stages) - 1,
            )
        )
    return tuple(boxes)


def _waterfall(
    trace: DropOffTrace, groups: list[DropGroup], loaded: bool
) -> tuple[WaterfallColumn, ...]:
    first = trace.stages[0]
    read = first.stage is Stage.IMPORT
    columns = [
        WaterfallColumn(
            "Read" if read else "Start",
            "lines in the file" if read else "rows in the first table",
            0,
            total=trace.rows_start,
        )
    ]
    by_stage = {g.stage: i for i, g in enumerate(groups)}
    for stage in trace.stages:
        label = _STAGE[stage.stage]
        columns.append(
            WaterfallColumn(
                label,
                f"{stage.rows_out:,} left",
                max(0, trace.rows_start - stage.rows_in),
                max(0, stage.rows_in - stage.rows_out),
                danger=stage.stage is Stage.LOAD,
                group=by_stage.get(label),
            )
        )
    lost = max(0, trace.rows_start - trace.rows_end)
    columns.append(
        WaterfallColumn(
            "Committed" if loaded else "So far",
            "in Salesforce" if loaded else "not loaded yet",
            lost,
            total=trace.rows_end,
        )
    )
    return tuple(columns)


def _reasons(groups: list[DropGroup]) -> tuple[ReasonRow, ...]:
    lines = [(g.stage, line) for g in groups for line in g.lines]
    # sorted() is stable, so ties keep stage order.
    ranked = sorted(lines, key=lambda pair: -pair[1].rows)
    return tuple(ReasonRow(i + 1, stage, line) for i, (stage, line) in enumerate(ranked))


def _line(drop: Drop, largest: int) -> DropLine:
    action = _ACTION.get(drop.reason, DropAction.NONE)
    return DropLine(
        rows=drop.rows,
        share=drop.rows / largest,
        words=_REASON[drop.reason],
        code=drop.code,
        field=drop.field,
        action=action,
        kept=_KEPT.get(drop.reason, ""),
    )


def _group(stage: StageStep, largest: int) -> DropGroup | None:
    lines = [_line(d, largest) for d in sorted(stage.drops, key=lambda d: -d.rows)]
    if stage.unexplained:
        lines.append(
            DropLine(
                rows=stage.unexplained,
                share=stage.unexplained / largest,
                words=UNEXPLAINED,
                kept="Unexplained",
                unexplained=True,
            )
        )
    total = sum(line.rows for line in lines)
    return DropGroup(_STAGE[stage.stage], total, tuple(lines)) if lines else None


def ticks(lost: int) -> tuple[int, ...]:
    """Axis marks: 0, round steps, and the total lost (a step too near it is left out)."""
    if lost <= 0:
        return (0,)
    raw = lost / 4
    magnitude = 10 ** (len(str(int(raw))) - 1)
    steps = (1, 2, 2.5, 5, 10) if magnitude >= 10 else (1, 2, 5, 10)
    step = next(m * magnitude for m in steps if m * magnitude >= raw)
    marks = [int(k * step) for k in range(int(lost // step) + 1)]
    kept = [mark for mark in marks if lost - mark > step * 0.3]
    return (*kept, lost)


def drop_off_view(trace: DropOffTrace) -> DropOffView:
    """The tab's words and numbers for one trace."""
    sizes = [d.rows for s in trace.stages for d in s.drops]
    sizes += [s.unexplained for s in trace.stages if s.unexplained]
    if trace.gaps:
        sizes.append(trace.gaps)
    largest = max(sizes, default=1)
    groups = [g for s in trace.stages if (g := _group(s, largest)) is not None]
    if trace.gaps:
        line = DropLine(trace.gaps, trace.gaps / largest, GAP, kept="Unexplained", unexplained=True)
        groups.append(DropGroup(GAP_STAGE, trace.gaps, (line,)))
    loaded = trace.stages[-1].stage is Stage.LOAD
    left = trace.rows_start - trace.rows_end
    reasons = _reasons(groups)
    unexplained = sum(s.unexplained for s in trace.stages) + trace.gaps
    end = "committed" if loaded else "so far"
    return DropOffView(
        headline=f"{_rows(trace.rows_start)} at the start, {trace.rows_end:,} {end}",
        accounted=trace.accounted,
        chip=ACCOUNTED if trace.accounted else f"{_rows(unexplained)} unexplained",
        strip=_strip(trace),
        groups_heading=(
            f"Why the {_rows(left)} left, by stage"
            if loaded
            else f"Why the {_rows(left)} left so far, by stage"
        ),
        scale_note=(
            f"Bars compare these groups with each other, longest = {_rows(largest)}"
            if groups
            else NOTHING_LEFT
        ),
        groups=tuple(groups),
        notes=trace.notes,
        loaded=loaded,
        waterfall=_waterfall(trace, groups, loaded),
        lost=max(0, left),
        reasons=reasons,
        reasons_heading=(
            f"Why {_rows(left)} didn't reach Salesforce, largest first"
            if loaded
            else f"Why {_rows(left)} left so far, largest first"
        ),
        reasons_scale=(
            f"{len(reasons)} {'reason' if len(reasons) == 1 else 'reasons'} \u00b7 bars compare "
            f"reasons with each other, longest = {_rows(largest)}, not a share of the "
            f"{trace.rows_start:,}"
            if reasons
            else NOTHING_LEFT
        ),
    )
