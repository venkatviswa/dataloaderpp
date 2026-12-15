"""The Load Advisor page's words and rules (INT-043, §11.8, ADV-01 to ADV-09, ADV-11).

Qt-free. The person describes the load (objects, record counts and operations), picks a
target in the tree or none, and asks for advice. Counts typed by hand are marked typed;
a count taken from a workspace table is measured (ADV-01). With no target the advice is
offline; with a target it reads the target's cached schema (Schema snapshot, no request),
or, when the person turns the snapshot off, signs in and reads describes and ``/limits``
(Connected). Every mode is read-only: this module holds no writer, no plan service and no
job service, and "Create draft plan" stays off until plans are made from the window.

``advice_job`` captures everything the advice needs on the window's thread and returns a
job that the page runs off it; ``show`` takes the result back on the window's thread.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final, Protocol

from pydantic import ValidationError

from dataloaderpp.application.advisor import AdvisorService, DescribeReader
from dataloaderpp.core.advisor import (
    SECTION_TITLES,
    Advice,
    CountSource,
    LineState,
    Mode,
    Scenario,
    ScenarioObject,
    Section,
    render_markdown,
)
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.mapping import Mapping
from dataloaderpp.core.mapping_versions import MappingVersion
from dataloaderpp.core.models import Operation
from dataloaderpp.core.preview import TableChoice
from dataloaderpp.core.routing import LimitsSource
from dataloaderpp.ui.data_view import table_label

READ_ONLY_NOTE: Final = (
    "Advice only. The advisor never writes to Salesforce or starts a load. A draft plan "
    "still goes through mapping, checks, budget and your approval."
)
DETERMINISM_NOTE: Final = "Same scenario and metadata give the same advice."
EXPORT_NOTE: Final = (
    "Every line cites the check or estimate that produced it. Exports leave out record values."
)
RULES_NOTE: Final = "Advisor rules v1 · no model used"
DRAFT_PLAN_REASON: Final = (
    "Draft plans are made with the plan step, which isn't in the window yet. "
    "Export the advice for now."
)
NO_ADVICE: Final = "Describe the load and choose Get advice."
NO_TARGET: Final = "None: offline advice from the counts only"
SNAPSHOT_TEXT: Final = "Offline: use the schema snapshot only"
NOT_BOUND: Final = (
    "This environment has no saved sign-in yet, so it has no schema snapshot. "
    "Connect it first, or clear the target for offline advice."
)
MAX_ROWS: Final = 50

#: How each mode is named on the screen.
MODE_WORDS: Final = {
    Mode.OFFLINE: "Offline",
    Mode.SNAPSHOT: "Schema snapshot",
    Mode.CONNECTED: "Connected",
}

_STATES: Final = {
    LineState.INFO: ("•", "", "neutral"),
    LineState.WARNING: ("⚠", "Warning", "warning"),
    LineState.BLOCKED: ("✕", "Blocks", "danger"),
    LineState.NOT_CHECKED: ("?", "Not checked", "muted"),
}

EXPORT_KINDS: Final = {"markdown": "load-advice.md", "json": "load-advice.json"}


class AdvisorInputError(DataLoaderError):
    """The load as described can't be advised on; the message says what to fix."""

    code = "advisor_input"


class TablesPort(Protocol):
    def tables(
        self, workspace_id: str, *, active_client: str | None
    ) -> tuple[TableChoice, ...]: ...


class SavedMappingsPort(Protocol):
    def mappings(self, workspace_id: str, *, active_client: str | None) -> list[MappingVersion]: ...

    def load(
        self,
        workspace_id: str,
        mapping_id: str,
        version: int | None = None,
        *,
        active_client: str | None,
    ) -> tuple[MappingVersion, Mapping]: ...


@dataclass(frozen=True, slots=True)
class AdvisorSources:
    """What the advice may read for one target: describes (cached or connected) and, when
    connected, ``/limits``. ``snapshot`` says no request was made."""

    describes: DescribeReader | None
    limits: LimitsSource | None
    snapshot: bool
    org_id: str | None = None


#: (environment ID, connected) to the sources, or None when the environment was never
#: bound. Connected signs in; the page calls it off the window's thread.
AdvisorPort = Callable[[str, bool], AdvisorSources | None]


@dataclass(slots=True)
class ScenarioRow:
    name: str = ""
    records: int = 0
    operation: Operation = Operation.INSERT
    counted: CountSource = CountSource.TYPED
    #: The table a measured count came from, as the table pickers name it.
    table: str | None = None

    @property
    def counted_text(self) -> str:
        if self.counted is CountSource.MEASURED:
            return "measured"
        return "typed"


@dataclass(frozen=True, slots=True)
class AdviceRow:
    section: str
    symbol: str
    state_text: str
    tone: str
    text: str
    citation: str


@dataclass(frozen=True, slots=True)
class AdviceView:
    heading: str
    mode_text: str
    rows: tuple[AdviceRow, ...]
    not_checked: tuple[AdviceRow, ...]
    blocked: int
    warnings: int


@dataclass(slots=True)
class _State:
    workspace_id: str | None = None
    client_id: str | None = None
    environment_id: str | None = None
    label: str = ""
    snapshot: bool = True
    rows: list[ScenarioRow] = field(default_factory=list)
    advice: Advice | None = None
    view: AdviceView | None = None
    org_id: str | None = None
    target_text: str = ""


def _row_view(line_section: Section, state: LineState, text: str, citation: str) -> AdviceRow:
    symbol, words, tone = _STATES[state]
    return AdviceRow(
        section=SECTION_TITLES.get(line_section, "Scenario"),
        symbol=symbol,
        state_text=words,
        tone=tone,
        text=text,
        citation=citation,
    )


def _plural(count: int, one: str, many: str) -> str:
    return f"{count:,} {one if count == 1 else many}"


def advice_json(advice: Advice) -> str:
    """The advice as `dlpp advise --format json` writes it (ADV-11)."""
    return json.dumps(advice.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n"


class AdvisorPresenter:
    """The Advisor page's state over the advisor service and the workspace."""

    def __init__(
        self, tables: TablesPort, mappings: SavedMappingsPort, sources: AdvisorPort
    ) -> None:
        self._tables = tables
        self._mappings = mappings
        self._sources = sources
        self._state = _State(rows=[ScenarioRow()])

    # -- where -------------------------------------------------------------------------

    def set_workspace(self, workspace_id: str | None, client_id: str | None) -> None:
        state = self._state
        if workspace_id != state.workspace_id:
            state.rows = [row for row in state.rows if row.counted is CountSource.TYPED]
            if not state.rows:
                state.rows = [ScenarioRow()]
        state.workspace_id, state.client_id = workspace_id, client_id

    def set_environment(self, environment_id: str | None, label: str) -> None:
        state = self._state
        if environment_id != state.environment_id:
            self._clear_advice()
        state.environment_id, state.label = environment_id, label

    @property
    def environment_id(self) -> str | None:
        return self._state.environment_id

    @property
    def target_text(self) -> str:
        state = self._state
        return state.label if state.environment_id else NO_TARGET

    @property
    def snapshot(self) -> bool:
        return self._state.snapshot

    def set_snapshot(self, snapshot: bool) -> None:
        if snapshot != self._state.snapshot:
            self._clear_advice()
        self._state.snapshot = snapshot

    @property
    def mode(self) -> Mode:
        """The mode the next advice runs in."""
        state = self._state
        if state.environment_id is None:
            return Mode.OFFLINE
        return Mode.SNAPSHOT if state.snapshot else Mode.CONNECTED

    @property
    def needs_sign_in(self) -> bool:
        return self.mode is Mode.CONNECTED

    def _clear_advice(self) -> None:
        self._state.advice, self._state.view, self._state.org_id = None, None, None

    # -- the scenario rows ----------------------------------------------------------------

    @property
    def rows(self) -> tuple[ScenarioRow, ...]:
        return tuple(self._state.rows)

    def add_row(self) -> int:
        if len(self._state.rows) >= MAX_ROWS:
            msg = f"A scenario can list at most {MAX_ROWS} objects."
            raise AdvisorInputError(msg)
        self._state.rows.append(ScenarioRow())
        self._clear_advice()
        return len(self._state.rows) - 1

    def remove_row(self, index: int) -> None:
        rows = self._state.rows
        del rows[index]
        if not rows:
            rows.append(ScenarioRow())
        self._clear_advice()

    def set_name(self, index: int, name: str) -> None:
        self._state.rows[index].name = name.strip()
        self._clear_advice()

    def set_records(self, index: int, records: int) -> None:
        """A count typed by the person (ADV-01)."""
        row = self._state.rows[index]
        row.records, row.counted, row.table = max(records, 0), CountSource.TYPED, None
        self._clear_advice()

    def set_operation(self, index: int, operation: Operation) -> None:
        self._state.rows[index].operation = operation
        self._clear_advice()

    def table_choices(self) -> list[tuple[str, str]]:
        """The workspace's tables with a known row count, as (artifact ID, label)."""
        state = self._state
        if state.workspace_id is None:
            return []
        tables = self._tables.tables(state.workspace_id, active_client=state.client_id)
        return [(t.artifact_id, table_label(t)) for t in tables if t.rows is not None]

    def count_from_table(self, index: int, artifact_id: str) -> None:
        """Take a row's count from a workspace table: measured (ADV-01)."""
        state = self._state
        if state.workspace_id is None:
            raise AdvisorInputError("Open a workspace to count from its tables.")
        tables = self._tables.tables(state.workspace_id, active_client=state.client_id)
        table = next((t for t in tables if t.artifact_id == artifact_id), None)
        if table is None or table.rows is None:
            raise AdvisorInputError("That table has no row count.")
        row = state.rows[index]
        row.records, row.counted, row.table = table.rows, CountSource.MEASURED, table_label(table)
        self._clear_advice()

    def use_saved_mappings(self) -> int:
        """Add a row for each saved mapping's object and operation not listed yet."""
        state = self._state
        if state.workspace_id is None:
            raise AdvisorInputError("Open a workspace to use its saved mappings.")
        listed = {row.name.lower() for row in state.rows if row.name}
        added = 0
        seen: set[str] = set()
        for version in self._mappings.mappings(state.workspace_id, active_client=state.client_id):
            if version.mapping_id in seen:
                continue
            seen.add(version.mapping_id)
            _record, mapping = self._mappings.load(
                state.workspace_id, version.mapping_id, active_client=state.client_id
            )
            if mapping.object.lower() in listed:
                continue
            listed.add(mapping.object.lower())
            blank = next((r for r in state.rows if not r.name and r.records == 0), None)
            row = blank if blank is not None else ScenarioRow()
            if blank is None:
                if len(state.rows) >= MAX_ROWS:
                    break
                state.rows.append(row)
            row.name, row.operation = mapping.object, Operation(mapping.operation.value)
            added += 1
        if added:
            self._clear_advice()
        return added

    @property
    def counts_line(self) -> str:
        """Which counts were typed and which measured, and from which table (ADV-01)."""
        parts: list[str] = []
        for row in self._state.rows:
            if not row.name:
                continue
            if row.counted is CountSource.MEASURED:
                parts.append(f"{row.name} count measured from {row.table}")
            else:
                parts.append(f"{row.name} count typed by you")
        return " · ".join(parts)

    def scenario(self) -> Scenario:
        """The scenario as described; the message says what to fix."""
        rows = [row for row in self._state.rows if row.name or row.records]
        if not rows:
            raise AdvisorInputError("Add at least one object with its record count.")
        if any(not row.name for row in rows):
            raise AdvisorInputError("Each row needs an object API name, such as Account.")
        names = [row.name.lower() for row in rows]
        if len(set(names)) != len(names):
            raise AdvisorInputError("Each object may appear once.")
        try:
            return Scenario(
                objects=tuple(
                    ScenarioObject(
                        name=row.name,
                        operation=row.operation,
                        records=row.records,
                        counted=row.counted,
                    )
                    for row in rows
                )
            )
        except ValidationError as error:
            bad = next((row.name for row in rows if not _api_name(row.name)), None)
            if bad is not None:
                msg = f"{bad!r} isn't an object API name, such as Account or Invoice__c."
                raise AdvisorInputError(msg) from error
            raise AdvisorInputError("Check the object names and counts.") from error

    # -- advice ---------------------------------------------------------------------------

    def advice_job(self) -> Callable[[], tuple[Advice, str | None]]:
        """Capture the scenario and target now; the job reads (and, Connected, signs in)
        off the window's thread and returns the advice with the org ID it read."""
        scenario = self.scenario()
        environment_id, mode = self._state.environment_id, self.mode
        sources = self._sources

        def job() -> tuple[Advice, str | None]:
            if environment_id is None or mode is Mode.OFFLINE:
                return AdvisorService().advise(scenario), None
            found = sources(environment_id, mode is Mode.CONNECTED)
            if found is None:
                raise AdvisorInputError(NOT_BOUND)
            service = AdvisorService(
                describes=found.describes, limits=found.limits, snapshot=found.snapshot
            )
            return service.advise(scenario), found.org_id

        return job

    def show(self, outcome: tuple[Advice, str | None]) -> AdviceView:
        """Take a finished job's advice on the window's thread."""
        advice, org_id = outcome
        state = self._state
        state.advice, state.org_id = advice, org_id
        state.view = self._view(advice)
        return state.view

    def advise_now(self) -> AdviceView:
        """Run the job here (tests and offline advice)."""
        return self.show(self.advice_job()())

    @property
    def advice(self) -> Advice | None:
        return self._state.advice

    @property
    def view(self) -> AdviceView | None:
        return self._state.view

    def _view(self, advice: Advice) -> AdviceView:
        state = self._state
        scenario = next(
            (line.text for line in advice.lines if line.section is Section.SCENARIO), ""
        )
        target = ""
        if state.environment_id is not None:
            org = f" ({state.org_id})" if state.org_id else ""
            target = f" into {state.label}{org}"
        heading = f"{scenario.rstrip('.')}{target}"
        rows: list[AdviceRow] = []
        not_checked: list[AdviceRow] = []
        for line in advice.lines:
            if line.section is Section.SCENARIO:
                continue
            row = _row_view(line.section, line.state, line.text, line.citation())
            if line.section is Section.NOT_CHECKED:
                not_checked.append(row)
            else:
                rows.append(row)
        states = [line.state for line in advice.lines]
        return AdviceView(
            heading=heading,
            mode_text=MODE_WORDS[advice.mode],
            rows=tuple(rows),
            not_checked=tuple(not_checked),
            blocked=states.count(LineState.BLOCKED),
            warnings=states.count(LineState.WARNING),
        )

    @property
    def summary(self) -> str:
        view = self._state.view
        if view is None:
            return NO_ADVICE
        if view.blocked:
            return f"{_plural(view.blocked, 'line blocks', 'lines block')} the load as described."
        if view.warnings:
            return f"No blocks; {_plural(view.warnings, 'warning', 'warnings')}."
        return "No blocks or warnings in what was checked."

    # -- exports (ADV-11) -----------------------------------------------------------------

    def export_text(self, kind: str) -> str:
        advice = self._state.advice
        if advice is None:
            raise AdvisorInputError(NO_ADVICE)
        if kind == "markdown":
            return render_markdown(advice)
        if kind == "json":
            return advice_json(advice)
        msg = f"Unknown export {kind!r}."
        raise AdvisorInputError(msg)

    def export(self, kind: str, path: Path) -> str:
        """Write the advice to ``path`` (the save dialog already asked about replacing)."""
        text = self.export_text(kind)
        path.write_text(text, encoding="utf-8")
        return f"Saved the advice to {path.name}."


def _api_name(name: str) -> bool:
    try:
        ScenarioObject(name=name, operation=Operation.INSERT, records=0)
    except ValidationError:
        return False
    return True


def operations() -> Sequence[Operation]:
    """The operations the advisor knows, in the order the picker lists them."""
    return tuple(Operation)


__all__ = [
    "DETERMINISM_NOTE",
    "DRAFT_PLAN_REASON",
    "EXPORT_KINDS",
    "EXPORT_NOTE",
    "MODE_WORDS",
    "NOT_BOUND",
    "NO_ADVICE",
    "NO_TARGET",
    "READ_ONLY_NOTE",
    "RULES_NOTE",
    "SNAPSHOT_TEXT",
    "AdviceRow",
    "AdviceView",
    "AdvisorInputError",
    "AdvisorPort",
    "AdvisorPresenter",
    "AdvisorSources",
    "ScenarioRow",
    "advice_json",
    "operations",
]
