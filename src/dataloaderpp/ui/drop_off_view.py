"""The Load page's "Where rows went" tab, in words and numbers (INT-133, boards 37 and 38).

Qt-free: ``drop_off_panel.py`` draws what ``drop_off_view`` builds from a ``DropOffTrace``.
The strip holds the rows at the start and after each stage, with what each stage took away.
Under it, every group of rows that left, by stage, with a bar that compares the groups with
each other (the longest is full width), because next to the rows that went on a small drop
would not show. Counts, reasons, check and error codes and field names only, never a value.
Each group names the one place that already holds its rows, where there is one.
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
        groups.append(DropGroup("Between stages", trace.gaps, (line,)))
    loaded = trace.stages[-1].stage is Stage.LOAD
    left = trace.rows_start - trace.rows_end
    unexplained = sum(s.unexplained for s in trace.stages) + trace.gaps
    end = "committed" if loaded else "so far"
    return DropOffView(
        headline=f"{_rows(trace.rows_start)} at the start, {trace.rows_end:,} {end}",
        accounted=trace.accounted,
        chip=ACCOUNTED if trace.accounted else f"{_rows(unexplained)} unexplained",
        strip=_strip(trace),
        groups_heading=(
            f"Where the {_rows(left)} that didn't reach Salesforce went"
            if loaded
            else f"Where the {_rows(left)} that left so far went"
        ),
        scale_note=(
            f"Bars compare these groups with each other, longest = {_rows(largest)}"
            if groups
            else NOTHING_LEFT
        ),
        groups=tuple(groups),
        notes=trace.notes,
        loaded=loaded,
    )
