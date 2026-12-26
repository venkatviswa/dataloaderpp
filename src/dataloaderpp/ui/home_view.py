"""What Home shows about a workspace, worked out without Qt (INT-057, GUI-01).

A workspace's place in the seven steps of the guided start is read from what it already
stores: its artifacts' step versions and its saved mappings. Nothing new is recorded for
it. A step with its own evidence is done; a step with none, before one that has evidence,
was skipped (never called done); the step after the last one with evidence is next.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Final, Protocol

from dataloaderpp.application.jobs.service import RESULT_STEP
from dataloaderpp.application.privacy.gate import APPROVAL_STEP
from dataloaderpp.application.profiling import STEP_VERSION as PROFILE_STEP
from dataloaderpp.application.transforms import RECIPE_PREFIX, STEP_PREFIX, is_table
from dataloaderpp.application.transforms.service import IMPORT_STEPS, MASK_PREFIX, RETRY_PREFIX
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.validation_runs import CLEAN_STEP, ISSUES_STEP, VALIDATED_PREFIX

#: The kinds of file Quick offline import takes, the same as `dlpp import`.
QUICK_IMPORT_SUFFIXES: Final = (".csv", ".xlsx", ".parquet")


class QuickImportFileError(DataLoaderError):
    code = "quick_import_file"

    def __init__(self) -> None:
        super().__init__("Quick offline import takes CSV, XLSX and Parquet files.")


class QuickImportReadError(DataLoaderError):
    """The file could not be read: it names no path or value, only what to check."""

    code = "quick_import_read"

    def __init__(self) -> None:
        super().__init__(
            "Quick offline import could not read that file. Check that it is a CSV, XLSX "
            "or Parquet file that no other program has open."
        )


class NoOpenWorkspaceError(DataLoaderError):
    """An import into the open workspace with none open (INT-093)."""

    code = "no_open_workspace"

    def __init__(self) -> None:
        super().__init__("Open a workspace first, then import a file into it.")


class Step(StrEnum):
    IMPORT = "Import"
    PROFILE = "Profile"
    PREPARE = "Prepare"
    #: The privacy step (INT-144): optional unless strict privacy is on for the workspace
    #: or its client, when a load needs a masked table the privacy gate approved.
    MASK = "Mask"
    MAP = "Map"
    VALIDATE = "Validate"
    LOAD = "Load"


STEPS: Final = tuple(Step)


class StepState(StrEnum):
    DONE = "done"
    SKIPPED = "skipped"
    CURRENT = "is next"
    TODO = "to do"


#: The page that carries on each step: the rail, the step strip and Home name them the same
#: way, in this order (INT-080).
STEP_PAGES: Final = {
    Step.IMPORT: "data",
    Step.PROFILE: "profile",
    Step.PREPARE: "prepare",
    Step.MASK: "mask",
    Step.MAP: "map",
    Step.VALIDATE: "validate",
    Step.LOAD: "jobs",
}

#: One bundled icon per step, on the rail, the step strip and the page mark alike (INT-087,
#: the approved Dec 16 step-flow mockups).
STEP_ICONS: Final = {
    Step.IMPORT: "file-text",
    Step.PROFILE: "chart-column",
    Step.PREPARE: "wand-sparkles",
    Step.MASK: "shield",
    Step.MAP: "arrow-left-right",
    Step.VALIDATE: "circle-check",
    Step.LOAD: "upload",
}

#: Whether a load through the steps needs each step, as ``step_flow`` enforces it (INT-107):
#: Map needs only an imported table, and Prepare with no steps hands the imported table on
#: as is (INT-094), so Profile and Prepare are the optional ones. Mask is optional unless
#: strict privacy is on (INT-144); its tip says so.
_STEP_NEED: Final = {
    Step.IMPORT: "Required",
    Step.PROFILE: "Optional",
    Step.PREPARE: "Optional",
    Step.MASK: "Optional",
    Step.MAP: "Required",
    Step.VALIDATE: "Required",
    Step.LOAD: "Required",
}

#: What each step is for, then what comes of it or how to skip it: the tip's second and
#: third lines (INT-087, INT-107).
_STEP_DOES: Final = {
    Step.IMPORT: (
        "Bring in a CSV, Excel or Parquet file.",
        "Every later step works on this table.",
    ),
    Step.PROFILE: (
        "See each column's values, gaps and types.",
        "To skip it, pick Prepare or Map.",
    ),
    Step.PREPARE: (
        "Clean the rows with a recipe you can run again.",
        "With no steps, Map gets the imported table as is.",
    ),
    Step.MASK: (
        "Find personal data and swap it for made-up values.",
        "Required when strict privacy is on for this client.",
    ),
    Step.MAP: (
        "Match the columns to Salesforce fields and save.",
        "Validate checks the rows against this mapping.",
    ),
    Step.VALIDATE: (
        "Check every row on your computer before sending.",
        "Load gets the rows that pass.",
    ),
    Step.LOAD: (
        "Plan the load, type its code to approve, then run.",
        "Nothing is sent before you approve.",
    ),
}


def step_name(step: Step) -> str:
    """The rail's and the strip's accessible name: "Step 5 of 7: Map"."""
    return f"Step {STEPS.index(step) + 1} of {len(STEPS)}: {step.value}"


def step_need(step: Step) -> str:
    """ "Required" or "Optional": whether a load through the steps needs ``step`` (INT-107)."""
    return _STEP_NEED[step]


#: INT-108: the steps that need a connected org. Map reads the object's fields from it and
#: Load sends the rows to it; Validate checks the rows here from the fields Map saved.
_NEEDS_ORG: Final = frozenset({Step.MAP, Step.LOAD})


def step_needs_org(step: Step) -> bool:
    """Whether ``step`` needs a connected Salesforce org (INT-108)."""
    return step in _NEEDS_ORG


def step_tip(step: Step) -> str:
    """The one tooltip a step has everywhere (INT-087, INT-107), in three short lines: its
    place with Required or Optional (and, since INT-108, whether it needs a connected org),
    what it is for, and what comes of it or how to skip it."""
    does, then = _STEP_DOES[step]
    org = " · Needs a connected org" if step_needs_org(step) else ""
    return f"{step_name(step)} · {step_need(step)}{org}\n{does}\n{then}"


def step_line(step: Step) -> str:
    """One line shown under the step strip (INT-113): whether the step is required, whether
    it needs a connected org, what it is for and what comes of it."""
    does, then = _STEP_DOES[step]
    org = " and needs a connected org" if step_needs_org(step) else ""
    return f"{step.value} is {step_need(step).lower()}{org}. {does} {then}"


def _reached(step: str) -> Step | None:
    """The step a stored artifact is evidence of, if any."""
    if step in IMPORT_STEPS:
        return Step.IMPORT
    if step == PROFILE_STEP:
        return Step.PROFILE
    if step.startswith((STEP_PREFIX, RECIPE_PREFIX)):
        return Step.PREPARE
    if step.startswith(MASK_PREFIX) or step == APPROVAL_STEP:
        return Step.MASK
    if step.startswith(VALIDATED_PREFIX):
        return Step.VALIDATE
    if step == RESULT_STEP:
        return Step.LOAD
    return None


@dataclass(frozen=True, slots=True)
class Progress:
    """A workspace's place in the seven steps. ``strict`` is True when strict privacy is on
    for the workspace or its client, so Mask is required (INT-144)."""

    states: tuple[StepState, ...]
    strict: bool = False

    @property
    def current(self) -> Step | None:
        return next(
            (s for s, state in zip(STEPS, self.states, strict=True) if state is StepState.CURRENT),
            None,
        )

    @property
    def done(self) -> int:
        return sum(state is StepState.DONE for state in self.states)

    @property
    def word(self) -> str:
        """The recent list's State column: a word, never a color (GUI-05)."""
        if self.states[-1] is StepState.DONE:
            return "Completed"
        if self.states[STEPS.index(Step.VALIDATE)] is StepState.DONE:
            return "Validated"
        if self.done:
            return "In progress"
        return "Empty"

    @property
    def summary(self) -> str:
        return f"{self.done} of {len(STEPS)} steps done"

    @property
    def resume_page(self) -> str:
        return STEP_PAGES[self.current or Step.LOAD]

    @property
    def resume_label(self) -> str:
        current = self.current
        if current is None:
            return "Review loads"
        if current is Step.IMPORT:
            return "Start Import"
        return f"Resume {current.value}"

    @property
    def description(self) -> str:
        """Every step's state in words, for the tooltip and screen readers."""
        return "; ".join(
            f"{step.value} {state.value}" for step, state in zip(STEPS, self.states, strict=True)
        )


def progress(
    step_versions: Iterable[str | None], *, mappings: int, strict: bool = False
) -> Progress:
    """The workspace's progress from its artifacts' step versions and its saved mappings.

    Mask counts as done once a masked table exists; with strict privacy on, only once the
    privacy gate approved one. Without strict privacy, Mask is never the step that is next:
    Map is (INT-144)."""
    versions = [step for step in step_versions if step]
    reached = {found for step in versions if (found := _reached(step))}
    if strict and APPROVAL_STEP not in versions:
        reached.discard(Step.MASK)
    if mappings > 0:
        reached.add(Step.MAP)
    last = max((STEPS.index(step) for step in reached), default=-1)
    states: list[StepState] = []
    for index, step in enumerate(STEPS):
        if step in reached:
            states.append(StepState.DONE)
        elif index < last:
            states.append(StepState.SKIPPED)
        elif index == last + 1:
            states.append(StepState.CURRENT)
        else:
            states.append(StepState.TODO)
    mask = STEPS.index(Step.MASK)
    if not strict and states[mask] is StepState.CURRENT:
        states[mask] = StepState.TODO
        states[mask + 1] = StepState.CURRENT
    return Progress(states=tuple(states), strict=strict)


def progress_text(found: Progress) -> str:
    """The details pane's line: how many steps are done and which is next."""
    current = found.current
    following = f" · next: {current.value}" if current is not None else " · all steps done"
    return f"{found.summary}{following}"


def when_text(moment: datetime, now: datetime) -> str:
    """A time as people say it, read in the clock ``now`` carries."""
    local = moment.astimezone(now.tzinfo)
    clock = local.strftime("%I:%M %p").lstrip("0")
    day = local.date()
    today = now.date()
    if day == today:
        return f"Today, {clock}"
    if day == today - timedelta(days=1):
        return f"Yesterday, {clock}"
    month = local.strftime("%b")
    if day.year == today.year:
        return f"{month} {day.day}, {clock}"
    return f"{month} {day.day}, {day.year}"


def _count(number: int, word: str) -> str:
    return f"{number:,} {word}" if number == 1 else f"{number:,} {word}s"


def size_text(label: str, rows: int | None, columns: int | None) -> str:
    """The table line: its kind, then its rows and columns when known."""
    parts = [label]
    if rows is not None:
        parts.append(_count(rows, "row"))
    if columns is not None:
        parts.append(_count(columns, "column"))
    return " · ".join(parts)


def file_size_text(size: int) -> str:
    """A file's size in KB, MB or GB (decimal), rounded the way a file browser shows it."""
    if size < 1_000_000:
        return f"{max(1, round(size / 1_000)):,} KB"
    if size < 1_000_000_000:
        return f"{size / 1_000_000:.1f} MB"
    return f"{size / 1_000_000_000:.1f} GB"


def import_busy_line(name: str, size: int, *, cancelling: bool = False) -> str:
    """The bar over the pages while a file is read on the worker (INT-121). The parse
    can't tell how far it got, so the line names the file and its size."""
    if cancelling:
        return f"Cancelling the import of {name}. Nothing will be saved."
    return f"Reading {name} ({file_size_text(size)})… The rest of the window still works."


def table_label(step: str | None) -> str | None:
    """What made a table, in words (the workspace keeps no file name); None for an
    artifact that is not a table."""
    if not is_table(step):
        return None
    value = step or ""
    if value in IMPORT_STEPS:
        return "Imported table"
    if value.startswith(RECIPE_PREFIX):
        return "Recipe output"
    if value.startswith(RETRY_PREFIX):
        return "Retry table"
    if value.startswith(MASK_PREFIX):
        return "Masked table"
    if value == CLEAN_STEP:
        return "Validated clean rows"
    if value == ISSUES_STEP:
        return "Validated issue rows"
    return "Transformed table"


class StoredLike(Protocol):
    @property
    def id(self) -> str: ...
    @property
    def step_version(self) -> str | None: ...
    @property
    def created_at(self) -> datetime: ...
    @property
    def row_count(self) -> int: ...


def newest_table[A: StoredLike](artifacts: Sequence[A]) -> A | None:
    """The workspace's newest table, or None when it has none."""
    tables = [a for a in artifacts if is_table(a.step_version)]
    return max(tables, key=lambda a: (a.created_at, a.id), default=None)


@dataclass(frozen=True, slots=True)
class ContinueCard:
    """Home's Continue working card: the workspace to carry on and where it stands."""

    workspace_id: str
    name: str
    client: str
    table_line: str
    progress: Progress


# Opening a workspace goes to its next step (INT-109)


def open_label(found: Progress | None, *, is_open: bool) -> str:
    """The details panel's button: "Open" for another workspace; for the open one, the step
    it goes on to, so pressing it always does something you can see."""
    if not is_open:
        return "Open"
    current = found.current if found is not None else None
    return f"Continue: {current.value}" if current is not None else "Continue: Review loads"


def _where(found: Progress | None) -> str:
    current = found.current if found is not None else None
    if current is None:
        return "its loads. Every step is done"
    return f"its next step, {current.value}"


def open_tip(name: str, found: Progress | None, *, is_open: bool) -> str:
    """The button's tooltip: where pressing it takes you."""
    if is_open:
        return f"{name} is open. Goes on to {_where(found)}."
    return f"Opens {name} and goes to {_where(found)}."


def opened_message(name: str, found: Progress | None, *, was_open: bool) -> str:
    """The status bar after opening: what happened and what comes next."""
    start = f"{name} is open." if was_open else f"Opened {name}."
    current = found.current if found is not None else None
    if current is None:
        return f"{start} Every step is done, so here are its loads."
    return f"{start} Next step: {current.value}."
