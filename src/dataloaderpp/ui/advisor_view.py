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
    DESCRIBES_PER_OBJECT,
    SECTION_TITLES,
    Advice,
    AdviceLine,
    CountSource,
    LineState,
    Mode,
    Scenario,
    ScenarioObject,
    Section,
    render_markdown,
)
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.failure_review import FailureSummary, short_job
from dataloaderpp.core.load_settings import Adapter
from dataloaderpp.core.mapping import Mapping
from dataloaderpp.core.mapping_versions import MappingVersion
from dataloaderpp.core.models import Operation
from dataloaderpp.core.preview import TableChoice
from dataloaderpp.core.routing import LimitsSource, estimate_cost, recommend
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

#: The warning categories of the decision summary, by the rule a warning cites first
#: (INT-065). A rule not listed here counts as Other.
RISK_KINDS: Final = {
    "ADV-02": "Two-pass load",
    "ADV-03": "Parent links",
    "ADV-04": "Load settings",
    "LDS-01": "Load settings",
    "LDS-02": "Load settings",
    "VAL-01": "Mapping",
    "VAL-03": "Values",
    "VAL-04": "Parent keys",
    "VAL-05": "Keys",
    "BUD-01": "API budget",
    "BUD-03": "API budget",
    "BUD-04": "API budget",
    "ADV-08": "Schema snapshot",
}
API_WORDS: Final = {Adapter.BULK2: "Bulk 2.0", Adapter.COLLECTIONS: "REST Collections"}
#: Which sections each recommendation card holds (INT-065); a block or warning goes to
#: Risks whatever its section, so a line shows in one card only.
_CARD_SECTIONS: Final = {
    "order": (Section.ORDER, Section.LINK),
    "api": (Section.API, Section.COST),
}
_CARD_TITLES: Final = (
    ("order", "01", "Load order"),
    ("api", "02", "API recommendation"),
    ("risks", "03", "Risks"),
)
_ORDER_NOTES: Final = {
    "any order": "Any order",
    "parents first": "Parents first",
    "two passes": "Two passes",
    "one object": "One object",
}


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
    rules: tuple[str, ...] = ()
    state: LineState = LineState.INFO


@dataclass(frozen=True, slots=True)
class ApiChoice:
    """One object's step in the load and the API the router picks for it (ADV-04, BUD-02)."""

    step: int
    name: str
    operation: str
    records: int
    api: str
    jobs: int
    batches: int
    requests: int
    rules: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DecisionView:
    """The decision summary above the cards (INT-065): what to run, in which order, on
    which API, at what cost in requests, and what stands in the way."""

    order: tuple[str, ...]
    order_note: str
    choices: tuple[ApiChoice, ...]
    requests: int
    batches: int
    blocking: int
    warning_kinds: tuple[str, ...]

    @property
    def order_text(self) -> str:
        return " → ".join(self.order)

    @property
    def order_note_text(self) -> str:
        return _ORDER_NOTES.get(self.order_note, self.order_note)

    @property
    def api_text(self) -> str:
        return " · ".join(f"{choice.name}: {choice.api}" for choice in self.choices)

    @property
    def calls_text(self) -> str:
        return f"About {self.requests:,} requests · {self.batches:,} Bulk batches"

    @property
    def blocking_text(self) -> str:
        return _plural(self.blocking, "line", "lines") if self.blocking else "None"

    @property
    def warnings_text(self) -> str:
        return ", ".join(self.warning_kinds) or "None"


@dataclass(frozen=True, slots=True)
class AdviceCard:
    """One recommendation card (INT-065): 01 Load order, 02 API recommendation, 03 Risks."""

    key: str
    number: str
    title: str
    chip: str
    tone: str
    rows: tuple[AdviceRow, ...]


@dataclass(frozen=True, slots=True)
class AdviceView:
    heading: str
    mode_text: str
    rows: tuple[AdviceRow, ...]
    not_checked: tuple[AdviceRow, ...]
    blocked: int
    warnings: int
    decision: DecisionView | None = None
    cards: tuple[AdviceCard, ...] = ()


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


def _row_view(line: AdviceLine) -> AdviceRow:
    symbol, words, tone = _STATES[line.state]
    return AdviceRow(
        section=SECTION_TITLES.get(line.section, "Scenario"),
        symbol=symbol,
        state_text=words,
        tone=tone,
        text=line.text,
        citation=line.citation(),
        rules=tuple(dict.fromkeys(source.id for source in line.sources)),
        state=line.state,
    )


def _routed_name(line: AdviceLine) -> str | None:
    """The object an API line is about, from the router source it cites (``router X: n``)."""
    for source in line.sources:
        if source.id == "ADV-04" and source.input.startswith("router "):
            return source.input.removeprefix("router ").partition(": ")[0]
    return None


def _order_note(advice: Advice, order: Sequence[str]) -> str:
    lines = [line for line in advice.lines if line.section is Section.ORDER]
    if any(line.state is LineState.WARNING for line in lines):
        return "two passes"
    if len(order) <= 1:
        return "one object"
    if any(line.text.startswith("Load in any order") for line in lines):
        return "any order"
    return "parents first"


def decision_view(advice: Advice, scenario: Scenario) -> DecisionView:
    """The decision summary, from the advice's own lines and the same router and estimate
    the advice used (ADV-04, BUD-02), so it cannot disagree with them."""
    by_name = {item.name.lower(): item for item in scenario.objects}
    api_lines = [line for line in advice.lines if line.section is Section.API]
    order = [name for line in api_lines if (name := _routed_name(line)) is not None]
    choices: list[ApiChoice] = []
    requests = batches = 0
    for step, name in enumerate(order, start=1):
        item = by_name[name.lower()]
        route = recommend(item.records, item.name, scenario.settings, threshold=scenario.threshold)
        estimate = estimate_cost(route, scenario.settings)
        line = next(line for line in api_lines if _routed_name(line) == name)
        choices.append(
            ApiChoice(
                step=step,
                name=item.name,
                operation=item.operation.value.title(),
                records=item.records,
                api=API_WORDS[route.adapter],
                jobs=estimate.bulk_jobs,
                batches=estimate.bulk_batches,
                requests=estimate.api_requests,
                rules=tuple(dict.fromkeys(source.id for source in line.sources)),
            )
        )
        requests += estimate.api_requests
        batches += estimate.bulk_batches
    warnings = [line for line in advice.lines if line.state is LineState.WARNING]
    kinds = dict.fromkeys(
        RISK_KINDS.get(line.sources[0].id if line.sources else "", "Other") for line in warnings
    )
    return DecisionView(
        order=tuple(order),
        order_note=_order_note(advice, order),
        choices=tuple(choices),
        requests=requests + DESCRIBES_PER_OBJECT * len(order),
        batches=batches,
        blocking=sum(line.state is LineState.BLOCKED for line in advice.lines),
        warning_kinds=tuple(kinds),
    )


def _risk_chip(blocks: int, warnings: int) -> tuple[str, str]:
    parts = []
    if blocks:
        parts.append(_plural(blocks, "block", "blocks"))
    if warnings:
        parts.append(_plural(warnings, "warning", "warnings"))
    if not parts:
        return "Clear", "success"
    return " · ".join(parts), "danger" if blocks else "warning"


def advice_cards(advice: Advice, decision: DecisionView) -> tuple[AdviceCard, ...]:
    """The three recommendation cards; each advice line (but Scenario and Not checked)
    shows in exactly one of them."""
    shown = [
        line for line in advice.lines if line.section not in (Section.SCENARIO, Section.NOT_CHECKED)
    ]
    risky = (LineState.BLOCKED, LineState.WARNING)
    held: dict[str, list[AdviceLine]] = {"order": [], "api": [], "risks": []}
    for line in shown:
        if line.state in risky:
            held["risks"].append(line)
            continue
        key = next((k for k, sections in _CARD_SECTIONS.items() if line.section in sections), "api")
        held[key].append(line)
    held["risks"].sort(key=lambda line: line.state is not LineState.BLOCKED)
    cards: list[AdviceCard] = []
    for key, number, title in _CARD_TITLES:
        sections = _CARD_SECTIONS.get(key, ())
        states = {line.state for line in shown if line.section in sections}
        if key == "order":
            chip = f"{_plural(len(decision.order), 'object', 'objects')} · {decision.order_note}"
            tone = "warning" if decision.order_note == "two passes" else "info"
        elif key == "api":
            chip = decision.calls_text
            tone = (
                "danger"
                if LineState.BLOCKED in states
                else "warning"
                if LineState.WARNING in states
                else "info"
            )
        else:
            blocks = sum(line.state is LineState.BLOCKED for line in held[key])
            chip, tone = _risk_chip(blocks, len(held[key]) - blocks)
        cards.append(
            AdviceCard(
                key=key,
                number=number,
                title=title,
                chip=chip,
                tone=tone,
                rows=tuple(_row_view(line) for line in held[key]),
            )
        )
    return tuple(cards)


def _plural(count: int, one: str, many: str) -> str:
    return f"{count:,} {one if count == 1 else many}"


def advice_json(advice: Advice) -> str:
    """The advice as `dlpp advise --format json` writes it (ADV-11)."""
    return json.dumps(advice.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n"


#: INT-131: reads a workspace's kept failure summaries: (workspace ID, client ID).
PastFailuresPort = Callable[[str, str | None], Sequence[FailureSummary]]
#: The rule a past-failure warning cites (the board's PAST-FAILURES chip).
PAST_RULE: Final = "ADV-05"
REVIEW_THAT_JOB: Final = "Review that job"


class AdvisorPresenter:
    """The Advisor page's state over the advisor service and the workspace."""

    def __init__(
        self,
        tables: TablesPort,
        mappings: SavedMappingsPort,
        sources: AdvisorPort,
        past: PastFailuresPort | None = None,
    ) -> None:
        self._tables = tables
        self._mappings = mappings
        self._sources = sources
        self._past = past
        self._state = _State(rows=[ScenarioRow()])
        #: INT-131: short job IDs the past-failure lines cite, to their full IDs.
        self._jobs: dict[str, str] = {}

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
        past = self.past_failures()

        def job() -> tuple[Advice, str | None]:
            if environment_id is None or mode is Mode.OFFLINE:
                return AdvisorService().advise(scenario, past=past), None
            found = sources(environment_id, mode is Mode.CONNECTED)
            if found is None:
                raise AdvisorInputError(NOT_BOUND)
            service = AdvisorService(
                describes=found.describes, limits=found.limits, snapshot=found.snapshot
            )
            return service.advise(scenario, past=past), found.org_id

        return job

    def past_failures(self) -> tuple[FailureSummary, ...]:
        """INT-131: the workspace's kept failure summaries, read now; none while the
        Advisor setting is off or no workspace is open."""
        state = self._state
        if self._past is None or state.workspace_id is None:
            return ()
        try:
            found = tuple(self._past(state.workspace_id, state.client_id))
        except DataLoaderError, OSError:
            return ()
        self._jobs = {short_job(summary.job_id): summary.job_id for summary in found}
        return found

    def review_job(self, row: AdviceRow) -> str | None:
        """The full job ID a past-failure line cites, for its Review that job button."""
        if PAST_RULE not in row.rules:
            return None
        for short, job_id in self._jobs.items():
            if f"job {short}" in row.citation:
                return job_id
        return None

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
            row = _row_view(line)
            if line.section is Section.NOT_CHECKED:
                not_checked.append(row)
            else:
                rows.append(row)
        states = [line.state for line in advice.lines]
        decision: DecisionView | None = None
        cards: tuple[AdviceCard, ...] = ()
        try:
            decision = decision_view(advice, self.scenario())
        except DataLoaderError, KeyError:
            decision = None  # the rows changed under the advice; no summary rather than a wrong one
        if decision is not None:
            cards = advice_cards(advice, decision)
        return AdviceView(
            heading=heading,
            mode_text=MODE_WORDS[advice.mode],
            rows=tuple(rows),
            not_checked=tuple(not_checked),
            blocked=states.count(LineState.BLOCKED),
            warnings=states.count(LineState.WARNING),
            decision=decision,
            cards=cards,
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
    "API_WORDS",
    "DETERMINISM_NOTE",
    "DRAFT_PLAN_REASON",
    "EXPORT_KINDS",
    "EXPORT_NOTE",
    "MODE_WORDS",
    "NOT_BOUND",
    "NO_ADVICE",
    "NO_TARGET",
    "READ_ONLY_NOTE",
    "RISK_KINDS",
    "RULES_NOTE",
    "SNAPSHOT_TEXT",
    "AdviceCard",
    "AdviceRow",
    "AdviceView",
    "AdvisorInputError",
    "AdvisorPort",
    "AdvisorPresenter",
    "AdvisorSources",
    "ApiChoice",
    "DecisionView",
    "ScenarioRow",
    "advice_cards",
    "advice_json",
    "decision_view",
    "operations",
]
