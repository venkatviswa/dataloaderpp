"""Load Advisor engine (INT-041, §11.8, ADV-01 to ADV-09, ADV-11, AC-35).

The advisor answers "I have 200 accounts and 500 contacts, what should I do?" from the
engines that will run the load: the router and budget check (INT-035), preflight
(INT-027), lookups (INT-028), describe (INT-024) and load settings (INT-034). It adds no
Salesforce rules of its own: it orders, explains and cites. Every line carries the check,
rule or estimate ID and the input that produced it, and anything that needs the org is
listed as "not checked", never as passed. Inputs are counts, API names and check codes,
so no record value can reach the advice. Nothing here writes, plans or approves.

``job_hints`` (INT-124) reads how a finished Bulk job ran, from Salesforce's retries and
processing times, and names a likely cause in plain words. It only suggests: nothing
changes part size or order by itself.
"""

from __future__ import annotations

import hashlib
import heapq
import json
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Annotated, Any, ClassVar, Final, Literal, Protocol, Self

from pydantic import Field, model_validator

from dataloaderpp.core.bulk_query import JobDiagnostics
from dataloaderpp.core.errors import ContractError, DataLoaderError, FieldProblem, parse_contract
from dataloaderpp.core.failure_review import FailureSummary, latest_for, short_job, warning_text
from dataloaderpp.core.load_settings import Adapter, LoadSettings
from dataloaderpp.core.lookups import LookupReport
from dataloaderpp.core.mapping import Readiness
from dataloaderpp.core.models import Count, Operation, _Contract
from dataloaderpp.core.preflight import CheckCount, PreflightReport
from dataloaderpp.core.routing import (
    DEFAULT_THRESHOLD,
    PLANNING_AID,
    BudgetLine,
    BudgetPolicy,
    BudgetState,
    CostEstimate,
    OrgLimits,
    check_budget,
    estimate_cost,
    recommend,
)
from dataloaderpp.core.schema import ApiName, ObjectDescribe, external_id_fields

SCENARIO_VERSION: Final = 1
MAX_SCENARIO_BYTES: Final = 1024 * 1024
MAX_OBJECTS: Final = 50
MAX_RELATIONSHIPS: Final = 200
#: Every load describes each object once before it is planned (§9.2).
DESCRIBES_PER_OBJECT: Final = 1


class CountSource(StrEnum):
    """Whether a record count was typed by the user or measured from a file (ADV-01)."""

    TYPED = "typed"
    MEASURED = "measured"


class RelationshipSource(StrEnum):
    DESCRIBE = "describe"
    DECLARED = "declared"


class Mode(StrEnum):
    OFFLINE = "offline"
    #: Cached describes only: no request was made and ``/limits`` was not read (INT-043).
    SNAPSHOT = "snapshot"
    CONNECTED = "connected"


class Section(StrEnum):
    SCENARIO = "scenario"
    ORDER = "order"
    LINK = "link"
    API = "api"
    BLOCKS = "blocks"
    WARNINGS = "warnings"
    COST = "cost"
    NOT_CHECKED = "not_checked"


class LineState(StrEnum):
    INFO = "info"
    WARNING = "warning"
    BLOCKED = "blocked"
    NOT_CHECKED = "not_checked"


SECTION_TITLES: Final = {
    Section.ORDER: "Load order",
    Section.LINK: "Parent links",
    Section.API: "API choice",
    Section.BLOCKS: "Blocks",
    Section.WARNINGS: "Warnings",
    Section.COST: "API cost",
    Section.NOT_CHECKED: "Not checked",
}


class ScenarioTooLargeError(DataLoaderError):
    code: ClassVar[str] = "scenario_too_large"

    def __init__(self) -> None:
        super().__init__(f"A scenario file can be at most {MAX_SCENARIO_BYTES} bytes.")


class AdviceTargetExistsError(DataLoaderError):
    code: ClassVar[str] = "advice_target_exists"

    def __init__(self) -> None:
        super().__init__("The output file already exists; nothing was written.")


# The scenario file (ADV-01).


class ScenarioObject(_Contract):
    name: ApiName
    operation: Operation
    records: Count
    counted: CountSource = CountSource.TYPED


class DeclaredRelationship(_Contract):
    """Offline: ``child.field`` points at ``parent``."""

    child: ApiName
    field: ApiName
    parent: ApiName


class DeclaredExternalId(_Contract):
    """Offline: an external ID field on ``object``."""

    object: ApiName
    field: ApiName
    unique: bool = True


class Scenario(_Contract):
    schema_version: Literal[1] = SCENARIO_VERSION
    objects: Annotated[tuple[ScenarioObject, ...], Field(min_length=1, max_length=MAX_OBJECTS)]
    relationships: Annotated[
        tuple[DeclaredRelationship, ...], Field(max_length=MAX_RELATIONSHIPS)
    ] = ()
    external_ids: Annotated[
        tuple[DeclaredExternalId, ...], Field(max_length=MAX_RELATIONSHIPS)
    ] = ()
    settings: LoadSettings = LoadSettings()
    threshold: Annotated[int, Field(ge=1)] = DEFAULT_THRESHOLD

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        names = [item.name.lower() for item in self.objects]
        if len(set(names)) != len(names):
            raise ValueError("each object may appear once")
        if any(rel.child.lower() not in names for rel in self.relationships):
            raise ValueError("a declared relationship's child must be a scenario object")
        return self

    def object_names(self) -> dict[str, str]:
        """Lower-case name to the name as written."""
        return {item.name.lower(): item.name for item in self.objects}


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [key for key, _ in pairs]
    if len(set(keys)) != len(keys):
        msg = "duplicate key"
        raise ValueError(msg)
    return dict(pairs)


def _no_constant(name: str) -> Any:
    msg = "not a JSON number"
    raise ValueError(msg)


def _not_json() -> ContractError:
    return ContractError("Scenario", (FieldProblem(loc=(), type="json_invalid"),))


def parse_scenario(raw: bytes) -> Scenario:
    """A scenario from its file. JSON only; repeated keys and unknown keys are refused."""
    if len(raw) > MAX_SCENARIO_BYTES:
        raise ScenarioTooLargeError
    try:
        data = json.loads(
            raw.decode("utf-8"), object_pairs_hook=_no_duplicate_keys, parse_constant=_no_constant
        )
    except ValueError, UnicodeDecodeError, RecursionError:
        raise _not_json() from None
    if not isinstance(data, dict):
        raise _not_json()
    return parse_contract(Scenario, data)


def scenario_sha256(scenario: Scenario) -> str:
    canonical = json.dumps(scenario.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# Relationships and load order (ADV-02).


class Relationship(_Contract):
    child: ApiName
    field: ApiName
    parent: ApiName
    source: RelationshipSource

    def label(self) -> str:
        return f"{self.child}.{self.field}"


def _rel_key(rel: Relationship) -> tuple[str, str, str]:
    return (rel.child.lower(), rel.field.lower(), rel.parent.lower())


def relationships_from_describes(
    scenario: Scenario, describes: Mapping[str, ObjectDescribe]
) -> tuple[Relationship, ...]:
    """Createable lookups between scenario objects, from their describes."""
    names = scenario.object_names()
    found: list[Relationship] = []
    for lower, name in names.items():
        describe = describes.get(lower)
        if describe is None:
            continue
        for item in describe.fields:
            if item.createable is False:
                continue
            for target in item.reference_to:
                parent = names.get(target.lower())
                if parent is not None:
                    found.append(
                        Relationship(
                            child=name,
                            field=item.name,
                            parent=parent,
                            source=RelationshipSource.DESCRIBE,
                        )
                    )
    return tuple(sorted(found, key=_rel_key))


class TwoPass(_Contract):
    """Objects whose lookups point back at themselves or form a cycle."""

    objects: tuple[ApiName, ...]
    fields: tuple[str, ...]


class LoadOrder(_Contract):
    order: tuple[ApiName, ...]
    two_pass: tuple[TwoPass, ...] = ()


@dataclass
class _Tarjan:
    graph: Mapping[str, set[str]]
    index: dict[str, int] = field(default_factory=dict)
    low: dict[str, int] = field(default_factory=dict)
    stack: list[str] = field(default_factory=list)
    on_stack: set[str] = field(default_factory=set)
    components: list[list[str]] = field(default_factory=list)

    def run(self) -> list[list[str]]:
        for node in sorted(self.graph):
            if node not in self.index:
                self._visit(node)
        return self.components

    def _visit(self, node: str) -> None:
        self.index[node] = self.low[node] = len(self.index)
        self.stack.append(node)
        self.on_stack.add(node)
        for nxt in sorted(self.graph[node]):
            if nxt not in self.index:
                self._visit(nxt)
                self.low[node] = min(self.low[node], self.low[nxt])
            elif nxt in self.on_stack:
                self.low[node] = min(self.low[node], self.index[nxt])
        if self.low[node] == self.index[node]:
            component: list[str] = []
            while True:
                item = self.stack.pop()
                self.on_stack.discard(item)
                component.append(item)
                if item == node:
                    break
            self.components.append(sorted(component))


def load_order(objects: Sequence[str], relationships: Iterable[Relationship]) -> LoadOrder:
    """Parents before children; self-lookups and cycles need two passes; ties by name."""
    names = {name.lower(): name for name in objects}
    parents: dict[str, set[str]] = {lower: set() for lower in names}
    edges: list[Relationship] = []
    for rel in relationships:
        child, parent = rel.child.lower(), rel.parent.lower()
        if child in names and parent in names:
            parents[child].add(parent)
            edges.append(rel)
    components = _Tarjan(parents).run()
    owner = {node: index for index, comp in enumerate(components) for node in comp}
    waits = [
        {owner[p] for node in comp for p in parents[node]} - {index}
        for index, comp in enumerate(components)
    ]
    ready = [(comp[0], index) for index, comp in enumerate(components) if not waits[index]]
    heapq.heapify(ready)
    order: list[str] = []
    while ready:
        _, index = heapq.heappop(ready)
        order.extend(names[node] for node in components[index])
        for other, needs in enumerate(waits):
            if index in needs:
                needs.discard(index)
                if not needs:
                    heapq.heappush(ready, (components[other][0], other))
    two_pass: list[TwoPass] = []
    for comp in components:
        members = set(comp)
        loops = sorted(
            rel.label()
            for rel in edges
            if rel.child.lower() in members and rel.parent.lower() in members
        )
        if len(comp) > 1 or loops:
            two_pass.append(
                TwoPass(objects=tuple(names[node] for node in comp), fields=tuple(loops))
            )
    two_pass.sort(key=lambda item: item.objects[0].lower())
    return LoadOrder(order=tuple(order), two_pass=tuple(two_pass))


# Advice.


class AdviceSource(_Contract):
    """The check, rule or estimate ID and the input that produced a line (ADV-07)."""

    id: Annotated[str, Field(pattern=r"^[A-Z]{2,4}-\d{2}$")]
    input: Annotated[str, Field(min_length=1, max_length=200)]


class AdviceLine(_Contract):
    section: Section
    state: LineState
    text: Annotated[str, Field(min_length=1, max_length=1000)]
    sources: Annotated[tuple[AdviceSource, ...], Field(min_length=1)]

    def citation(self) -> str:
        return "; ".join(f"{source.id} {source.input}" for source in self.sources)


class Advice(_Contract):
    scenario_sha256: str
    mode: Mode
    lines: tuple[AdviceLine, ...]

    @property
    def blocked(self) -> bool:
        return any(line.state is LineState.BLOCKED for line in self.lines)


def _src(identifier: str, what: str) -> AdviceSource:
    return AdviceSource(id=identifier, input=what)


def _plural(count: int, noun: str, many: str | None = None) -> str:
    word = noun if count == 1 else (many if many is not None else f"{noun}s")
    return f"{count:,} {word}"


def _joined(parts: Sequence[str]) -> str:
    if len(parts) == 1:
        return parts[0]
    return f"{', '.join(parts[:-1])} and {parts[-1]}"


#: What each check means and how to clear it.
_CHECKS: Final[dict[str, tuple[str, str]]] = {
    "required_blank": ("have a blank required value", "Fill the value or map a default."),
    "key_blank": ("have a blank key", "Every row needs its key value."),
    "duplicate_key": ("repeat a key", "Remove or merge the repeated rows."),
    "bad_id": ("hold a value that is not a Salesforce ID", "Correct the IDs."),
    "id_wrong_object": ("hold an ID for another object", "Use IDs of this object."),
    "too_long": ("are longer than the field allows", "Shorten them; nothing is cut."),
    "not_a_number": ("are not numbers", "Correct the values."),
    "not_a_whole_number": ("are not whole numbers", "Round or correct them."),
    "number_too_large": ("are too large for the field", "Correct the values."),
    "too_many_decimals": ("have more decimals than the field", "Round them first."),
    "bad_date": ("are not dates in the chosen order", "Correct them or change the date order."),
    "bad_datetime": ("are not date-times", "Correct the values."),
    "datetime_without_zone": ("have times without a zone", "Set the source time zone."),
    "datetime_ambiguous": ("have a local time that happens twice", "Give these an offset."),
    "datetime_nonexistent": ("have a local time that never happens", "Correct these times."),
    "bad_boolean": ("are not true or false", "Use true or false."),
    "bad_email": (
        "are not valid email addresses",
        "Add a Check emails step in Prepare to tidy them, set them aside or clear them.",
    ),
    "picklist_value_invalid": (
        "hold values not active in the target",
        "Translate them or activate the values.",
    ),
    "picklist_value_unlisted": ("hold values not listed for the record type", "Check them."),
    "dependent_value_invalid": ("hold dependent values the controller does not allow", "Fix."),
    "dependent_value_unlisted": ("hold dependent values that cannot be checked", "Check them."),
    "record_type_unavailable": ("use a record type not available", "Pick an available one."),
    "address_code_in_name": (
        "send state or country codes to a name field",
        "Map the column to the Code field.",
    ),
    "address_name_unlisted": ("hold a state or country the org does not list", "Correct them."),
    "state_code_needs_country": (
        "have a state code with no country code",
        "Map or add a country code.",
    ),
    "lookup_not_found": ("have no matching parent key", "Load the parents or fix the keys."),
    "lookup_ambiguous": ("match more than one parent", "Use a unique key."),
    "lookup_bad_id": ("hold a parent ID that is not valid", "Correct the IDs."),
    "lookup_wrong_object": ("hold a parent ID for another object", "Correct the IDs."),
    "lookup_key_invalid": ("use a parent key field that cannot be searched", "Pick another."),
    "lookup_not_a_reference": ("use a lookup on a field that is not a lookup", "Fix the mapping."),
    "lookup_object_not_allowed": ("point at an object the field does not allow", "Fix it."),
    "required_missing": ("is not mapped and is required", "Map a column or a constant to it."),
    "unmapped_source": ("is not mapped", "Map it or exclude it."),
}
#: Value checks cite VAL-03 (lengths, numbers, dates, picklists, record types) unless
#: listed here: keys are VAL-05, required values VAL-01.
_VALUE_IDS: Final = {
    "key_blank": "VAL-05",
    "duplicate_key": "VAL-05",
    "required_blank": "VAL-01",
}
#: Load-setting gaps by the setting they concern.
_GAP_IDS: Final = {
    "duplicate_rules_not_on_bulk": "LDS-02",
    "assignment_active_not_on_bulk": "LDS-01",
    "assignment_rule_object_not_on_bulk": "LDS-01",
}
_STATES: Final = {
    Readiness.BLOCKED: LineState.BLOCKED,
    Readiness.WARNING: LineState.WARNING,
    Readiness.UNKNOWN: LineState.NOT_CHECKED,
}
_SECTION_FOR: Final = {
    LineState.BLOCKED: Section.BLOCKS,
    LineState.WARNING: Section.WARNINGS,
    LineState.NOT_CHECKED: Section.NOT_CHECKED,
}
_BUDGET_STATES: Final = {
    BudgetState.WITHIN: LineState.INFO,
    BudgetState.WARNING: LineState.WARNING,
    BudgetState.BLOCKED: LineState.BLOCKED,
    BudgetState.NOT_CHECKED: LineState.NOT_CHECKED,
}


def _lower_keys[V](reports: Mapping[str, V] | None) -> dict[str, V]:
    return {name.lower(): value for name, value in (reports or {}).items()}


def _lower_fields(loaded: Mapping[str, Collection[str]] | None) -> dict[str, set[str]] | None:
    if loaded is None:
        return None
    return {name.lower(): {item.lower() for item in fields} for name, fields in loaded.items()}


@dataclass
class _Builder:
    scenario: Scenario
    describes: Mapping[str, ObjectDescribe] | None
    limits: OrgLimits | None
    preflight: dict[str, PreflightReport]
    lookups: dict[str, LookupReport]
    policy: BudgetPolicy | None
    loaded: dict[str, set[str]] | None = None
    lines: dict[Section, list[AdviceLine]] = field(default_factory=dict)

    @property
    def offline(self) -> bool:
        return self.describes is None

    def add(self, section: Section, state: LineState, text: str, *sources: AdviceSource) -> None:
        self.lines.setdefault(section, []).append(
            AdviceLine(section=section, state=state, text=text, sources=sources)
        )

    def not_checked(self, text: str, *sources: AdviceSource) -> None:
        self.add(Section.NOT_CHECKED, LineState.NOT_CHECKED, text, *sources)

    # Sections.

    def scenario_line(self) -> None:
        parts = [
            f"{item.operation.value} {item.records:,} {item.name} ({item.counted.value})"
            for item in self.scenario.objects
        ]
        text = _joined(parts)
        self.add(
            Section.SCENARIO,
            LineState.INFO,
            text[0].upper() + text[1:] + ".",
            _src("ADV-01", "scenario"),
        )

    def relationships(self) -> tuple[Relationship, ...]:
        declared = [
            Relationship(
                child=rel.child,
                field=rel.field,
                parent=rel.parent,
                source=RelationshipSource.DECLARED,
            )
            for rel in self.scenario.relationships
        ]
        found = (
            relationships_from_describes(self.scenario, self.describes)
            if self.describes is not None
            else ()
        )
        if self.loaded is not None:
            loaded = self.loaded
            found = tuple(
                rel
                for rel in found
                if rel.child.lower() not in loaded or rel.field.lower() in loaded[rel.child.lower()]
            )
        merged: dict[tuple[str, str], Relationship] = {}
        for rel in (*found, *declared):
            merged.setdefault((rel.child.lower(), rel.field.lower()), rel)
        return tuple(sorted(merged.values(), key=_rel_key))

    def order(self, relationships: Sequence[Relationship]) -> tuple[str, ...]:
        names = [item.name for item in self.scenario.objects]
        result = load_order(names, relationships)
        cross = [
            rel
            for rel in relationships
            if rel.child.lower() != rel.parent.lower()
            and rel.parent.lower() in self.scenario.object_names()
        ]
        sources = sorted({(_input_for(rel)) for rel in cross}, key=str.lower) or ["scenario"]
        cited = [_src("ADV-02", what) for what in sources]
        if len(result.order) == 1:
            text = f"Load {result.order[0]}."
        elif not cross:
            text = "Load in any order: these objects do not point at each other."
        else:
            links = ", ".join(f"{rel.label()} -> {rel.parent}" for rel in cross)
            text = (
                f"Load {result.order[0]} first, then {', then '.join(result.order[1:])} ({links})."
            )
        self.add(Section.ORDER, LineState.INFO, text, *cited)
        for item in result.two_pass:
            what = sorted({_input_for(rel) for rel in relationships if rel.label() in item.fields})
            fields = _joined(list(item.fields))
            objs = _joined(list(item.objects))
            self.add(
                Section.ORDER,
                LineState.WARNING,
                f"{fields} point back into {objs}, so the load needs two passes: load {objs} "
                "without those fields first, then update them.",
                *(_src("ADV-02", one) for one in what or ["scenario"]),
            )
        return result.order

    def links(self, relationships: Sequence[Relationship]) -> None:
        for rel in relationships:
            self.link(rel)

    def link(self, rel: Relationship) -> None:
        parent = rel.parent
        describe = self.describes.get(parent.lower()) if self.describes is not None else None
        if describe is not None:
            candidates = [(item.name, item.unique) for item in external_id_fields(describe)]
            source = _src("ADV-03", f"describe {parent}")
        else:
            declared = sorted(
                (ext for ext in self.scenario.external_ids if ext.object.lower() == parent.lower()),
                key=lambda ext: (not ext.unique, ext.field.lower()),
            )
            candidates = [(ext.field, ext.unique) for ext in declared]
            source = _src("ADV-03", "declared")
            if not candidates:
                why = "offline" if self.offline else "no describe"
                self.not_checked(
                    f"External ID on {parent}: not checked ({why}); declare one in the scenario "
                    f"to link {rel.label()}.",
                    _src("ADV-03", "scenario"),
                )
                return
        if candidates:
            name, unique = candidates[0]
            kind = "external ID, unique" if unique else "external ID, not unique"
            self.add(
                Section.LINK,
                LineState.INFO,
                f"Link {rel.label()} to {parent} by {parent}.{name} ({kind}).",
                source,
            )
            return
        self.add(
            Section.LINK,
            LineState.WARNING,
            f"{parent} has no external ID field, so {rel.label()} cannot be linked by key. "
            f"Either query {parent} in the target and rewrite the keys to IDs before loading "
            f"{rel.child}, or create an external ID field on {parent}. Do not copy source "
            "record IDs.",
            source,
        )

    def api(self, order: Sequence[str]) -> list[CostEstimate]:
        by_name = {item.name: item for item in self.scenario.objects}
        estimates: list[CostEstimate] = []
        settings = self.scenario.settings
        for name in order:
            item = by_name[name]
            route = recommend(item.records, name, settings, threshold=self.scenario.threshold)
            estimate = estimate_cost(route, settings)
            estimates.append(estimate)
            if route.adapter is Adapter.COLLECTIONS:
                head = f"{name}: REST Collections, {_plural(estimate.api_requests, 'request')}."
            else:
                head = (
                    f"{name}: Bulk 2.0, {_plural(estimate.bulk_jobs, 'job')}, "
                    f"{_plural(estimate.bulk_batches, 'batch', 'batches')}, "
                    f"{_plural(estimate.api_requests, 'request')}."
                )
            self.add(
                Section.API,
                LineState.INFO,
                f"{head} {route.reason} {route.trade_off}",
                _src("ADV-04", f"router {name}: {item.records:,} {item.counted.value}"),
                _src("DEC-10", f"threshold {route.threshold:,}"),
                _src("BUD-02", "estimate"),
            )
            for gap in route.gaps:
                self.add(
                    Section.WARNINGS,
                    LineState.WARNING,
                    f"{name}: {gap.message}",
                    _src(_GAP_IDS.get(gap.code, "ADV-04"), f"load settings: {gap.code}"),
                )
        uses_collections = any(e.adapter is Adapter.COLLECTIONS for e in estimates)
        if uses_collections and not settings.duplicate_header:
            self.not_checked(
                "Duplicate rules run as the org has them set on Collections; no duplicate-rule "
                "header is sent.",
                _src("LDS-02", "load settings"),
            )
        return estimates

    def checks(self, item: str) -> None:
        report = self.preflight.get(item.lower())
        if report is None:
            self.not_checked(
                f"Values for {item}: not checked (no file and mapping given).",
                _src("ADV-05", "scenario"),
            )
        else:
            for finding in report.mapping.findings:
                state = _STATES.get(finding.readiness)
                if state is None:
                    continue
                phrase, how = _CHECKS.get(finding.code, (f"failed {finding.code}", ""))
                where = f"field {finding.target}" if finding.target else "a source column"
                self.add(
                    _SECTION_FOR[state],
                    state,
                    f"{item}: {where} {phrase}. {how}".strip(),
                    _src("VAL-01", f"mapping {item}: {finding.code}"),
                )
            for count in report.counts:
                self.count_line(item, count, _VALUE_IDS.get(count.code, "VAL-03"), "preflight")

    def parent_keys(self, item: str, children: set[str]) -> None:
        report = self.lookups.get(item.lower())
        if report is None:
            if item.lower() in children:
                why = "offline" if self.offline else "no lookup check run"
                self.not_checked(
                    f"Parent keys for {item}: not checked ({why}).", _src("VAL-04", "scenario")
                )
            return
        for count in report.counts:
            self.count_line(item, count, "VAL-04", "lookups")

    def count_line(self, item: str, count: CheckCount, identifier: str, what: str) -> None:
        state = _STATES.get(count.readiness)
        if state is None:
            return
        phrase, how = _CHECKS.get(
            count.code, (f"failed {count.code}", "See the report for the rows.")
        )
        if state is LineState.NOT_CHECKED:
            text = f"{item}.{count.field}: {_plural(count.rows, 'row')} not checked ({count.code})."
        else:
            text = f"{item}: {_plural(count.rows, 'row')} on {count.field} {phrase}. {how}"
        self.add(_SECTION_FOR[state], state, text, _src(identifier, f"{what} {item}: {count.code}"))

    def cost(self, estimates: Sequence[CostEstimate]) -> None:
        extra = DESCRIBES_PER_OBJECT * len(estimates) + sum(
            report.queries for report in self.lookups.values()
        )
        bulk = [e for e in estimates if e.adapter is Adapter.BULK2]
        total = CostEstimate(
            adapter=Adapter.BULK2 if bulk else Adapter.COLLECTIONS,
            records=sum(e.records for e in estimates),
            api_requests=sum(e.api_requests for e in estimates) + extra,
            bulk_jobs=sum(e.bulk_jobs for e in estimates),
            bulk_batches=sum(e.bulk_batches for e in estimates),
            bulk_records=sum(e.bulk_records for e in bulk),
        )
        self.add(
            Section.COST,
            LineState.INFO,
            f"About {total.api_requests:,} API requests and {total.bulk_batches:,} Bulk batches "
            "in total.",
            _src("BUD-02", "estimate, with one describe per object and the lookup queries"),
        )
        report = check_budget(total, self.limits, self.policy)
        for line in report.lines:
            self.budget_line(line)
        self.add(Section.COST, LineState.INFO, PLANNING_AID, _src("BUD-04", "estimate"))

    def budget_line(self, line: BudgetLine) -> None:
        state = _BUDGET_STATES[line.state]
        if state is LineState.NOT_CHECKED:
            why = "offline" if self.limits is None else "not in /limits"
            self.not_checked(f"{line.name}: not checked ({why}).", _src("BUD-01", "/limits"))
            return
        if line.remaining is None:
            self.add(
                Section.COST,
                state,
                f"{line.name}: {line.needed:,} of at most {line.maximum or 0:,}.",
                _src("BUD-03", "ceiling"),
            )
            return
        self.add(
            Section.COST,
            state,
            f"{line.name}: {line.needed:,} needed; {line.remaining:,} of {line.maximum or 0:,} "
            f"left now, {line.left_after or 0:,} after this load ({line.state.value}).",
            _src("BUD-01", "/limits"),
            _src("BUD-04", "policy"),
        )


def _input_for(rel: Relationship) -> str:
    return f"describe {rel.child}" if rel.source is RelationshipSource.DESCRIBE else "declared"


def _mode(*, offline: bool, snapshot: bool) -> Mode:
    if offline:
        return Mode.OFFLINE
    return Mode.SNAPSHOT if snapshot else Mode.CONNECTED


def advise(
    scenario: Scenario,
    *,
    describes: Mapping[str, ObjectDescribe] | None = None,
    limits: OrgLimits | None = None,
    preflight: Mapping[str, PreflightReport] | None = None,
    lookups: Mapping[str, LookupReport] | None = None,
    policy: BudgetPolicy | None = None,
    snapshot: bool = False,
    loaded: Mapping[str, Collection[str]] | None = None,
    past: Sequence[FailureSummary] = (),
) -> Advice:
    """The advice for ``scenario``. ``past`` holds the failure summaries kept while
    past-failure warnings are on (INT-131): a scenario object whose object and operation
    failed before gets a warning line citing that job; it never blocks. ``loaded`` names the fields each object's load fills (its
    mapping's targets): a lookup the describe shows but the load leaves out is no
    relationship of this load, so it orders nothing and needs no second pass (INT-111). With no describes it is offline (ADV-08). With
    ``snapshot`` the describes came from the schema cache and no request was made, so
    the advice says Schema snapshot and ``/limits`` stays not checked (INT-043)."""
    if snapshot and limits is not None:
        msg = "snapshot advice reads no /limits; pass one or the other"
        raise ValueError(msg)
    builder = _Builder(
        scenario=scenario,
        describes=_lower_keys(describes) if describes is not None else None,
        limits=limits,
        preflight=_lower_keys(preflight),
        lookups=_lower_keys(lookups),
        policy=policy,
        loaded=_lower_fields(loaded),
    )
    builder.scenario_line()
    relationships = builder.relationships()
    order = builder.order(relationships)
    builder.links(relationships)
    estimates = builder.api(order)
    children = {rel.child.lower() for rel in relationships}
    for name in order:
        builder.checks(name)
        builder.parent_keys(name, children)
    builder.cost(estimates)
    for item in scenario.objects:
        summary = latest_for(past, item.name, item.operation)
        if summary is not None:
            builder.add(
                Section.WARNINGS,
                LineState.WARNING,
                f"Past failures: {warning_text(summary)}",
                _src("ADV-05", f"past failures, job {short_job(summary.job_id)}"),
            )
    if snapshot and describes is not None:
        cached = {name.lower() for name in describes}
        for item in scenario.objects:
            if item.name.lower() not in cached:
                builder.not_checked(
                    f"{item.name}: not in the schema snapshot; connect to describe it.",
                    _src("ADV-08", "schema snapshot"),
                )
    builder.not_checked(
        "Translations (owners, queues, record types): not checked (no translation table).",
        _src("ADV-05", "scenario"),
    )
    lines = tuple(line for section in Section for line in builder.lines.get(section, []))
    return Advice(
        scenario_sha256=scenario_sha256(scenario),
        mode=_mode(offline=builder.offline, snapshot=snapshot),
        lines=lines,
    )


# Exports (ADV-11).


def render_text(advice: Advice) -> str:
    out: list[str] = []
    for line in advice.lines:
        if line.section is Section.SCENARIO:
            out.append(f"Scenario: {line.text}  [{line.citation()}]")
    out.append(f"Mode: {advice.mode.value}")
    for section, title in SECTION_TITLES.items():
        items = [line for line in advice.lines if line.section is section]
        if not items:
            continue
        out += ["", title]
        out += [f"- {line.text}  [{line.citation()}]" for line in items]
    return "\n".join(out) + "\n"


def _md(text: str) -> str:
    for char in ("\\", "`", "*", "_", "[", "]", "<", ">", "#"):
        text = text.replace(char, "\\" + char)
    return text


def _md_citation(line: AdviceLine) -> str:
    return "; ".join(f"`{s.id}` {_md(s.input)}" for s in line.sources)


def render_markdown(advice: Advice) -> str:
    out = ["# Load advice", ""]
    for line in advice.lines:
        if line.section is Section.SCENARIO:
            out += [f"**Scenario:** {_md(line.text)} ({_md_citation(line)})", ""]
    out += [f"**Mode:** {advice.mode.value}"]
    for section, title in SECTION_TITLES.items():
        items = [line for line in advice.lines if line.section is section]
        if not items:
            continue
        out += ["", f"## {title}", ""]
        out += [f"- {_md(line.text)} ({_md_citation(line)})" for line in items]
    return "\n".join(out) + "\n"


# How a Bulk job ran (INT-124)

#: Retries on an ingest job from which Salesforce's own retrying points at locks or size.
MANY_RETRIES: Final = 10
#: Share of processing time spent in Apex above which automation is named as the cause.
AUTOMATION_SHARE: Final = 0.5


class RunNumbers(Protocol):
    """What ``job_hints`` reads: Salesforce's retries and times, None when not said."""

    @property
    def retries(self) -> int | None: ...
    @property
    def total_processing_ms(self) -> int | None: ...
    @property
    def apex_processing_ms(self) -> int | None: ...


@dataclass(frozen=True, slots=True)
class JobHint:
    """A plain-words reason a Bulk job failed or ran slowly, with its rule ID."""

    id: str
    text: str


_RETRIES_HINT: Final = JobHint(
    "JOB-RETRIES",
    "Salesforce retried this job's batches many times; try smaller parts or check for "
    "record locks.",
)
_AUTOMATION_HINT: Final = JobHint(
    "JOB-AUTOMATION",
    "Most time went to triggers, flows or other automation on this object.",
)


def job_hints(ran: RunNumbers) -> tuple[JobHint, ...]:
    """The hints a finished Bulk job's numbers call for: many retries, then automation
    taking more than half the processing time. A number Salesforce didn't give gives no
    hint."""
    hints: list[JobHint] = []
    if ran.retries is not None and ran.retries >= MANY_RETRIES:
        hints.append(_RETRIES_HINT)
    total, apex = ran.total_processing_ms, ran.apex_processing_ms
    if total and apex is not None and apex > total * AUTOMATION_SHARE:
        hints.append(_AUTOMATION_HINT)
    return tuple(hints)


__all__ = [
    "AUTOMATION_SHARE",
    "MANY_RETRIES",
    "MAX_SCENARIO_BYTES",
    "SCENARIO_VERSION",
    "Advice",
    "AdviceLine",
    "AdviceSource",
    "AdviceTargetExistsError",
    "CountSource",
    "DeclaredExternalId",
    "DeclaredRelationship",
    "JobDiagnostics",
    "JobHint",
    "LineState",
    "LoadOrder",
    "Mode",
    "Relationship",
    "RelationshipSource",
    "RunNumbers",
    "Scenario",
    "ScenarioObject",
    "ScenarioTooLargeError",
    "Section",
    "TwoPass",
    "advise",
    "job_hints",
    "load_order",
    "parse_scenario",
    "relationships_from_describes",
    "render_markdown",
    "render_text",
    "scenario_sha256",
]
