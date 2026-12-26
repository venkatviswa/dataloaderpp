"""The Quick Load page's presenter (INT-044 part 2, SPEC §3.4, QL-01 to QL-05, QL-08).

Qt-free. It walks one object through the five steps by calling ``QuickLoadService`` and
nothing else that writes: the target, the file, the mapping, the check and the approval.
It keeps the step it is on and what each step returned, and words everything the page
shows: the stepper, the context line (QL-01), the mapping rows, the check's tiles and
reasons, and the approval screen's load summary and safeguards.

Two states are refusals of their own, not errors: a read-only target and a workspace in
strict privacy mode (QL-04). The page shows each as its own blocked banner. A production
target is not refused: approving it needs I understand this is a production load ticked as
well as the short code (INT-148).

Once a target is chosen the load stays on it: picking another environment in the tree
never retargets an open load (ENV-08). Going back past the check voids the drafted plan,
so a changed file, mapping or target can't be run on an old approval.

Sending batches is the ``LoadRunner``'s job. A window given none can draft and show the
plan, but Run stays off with its reason; nothing is approved and no job is started.
"""

from __future__ import annotations

import getpass
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path
from typing import Final, Protocol

from dataloaderpp.application.advisor import AdvisorService
from dataloaderpp.application.plans import PlanView
from dataloaderpp.application.quick_load import QuickLoadService
from dataloaderpp.application.routing import RoutingService
from dataloaderpp.application.validation import TargetChecks
from dataloaderpp.core.advisor import LineState
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.journal import JobRecord
from dataloaderpp.core.load_settings import Adapter, LoadSettings
from dataloaderpp.core.mapping import FieldEntry, Lookup, Mapping, Readiness
from dataloaderpp.core.models import Artifact, Operation
from dataloaderpp.core.plans import (
    EnvironmentReadOnlyError,
    PlanRequest,
    confirmation_matches,
)
from dataloaderpp.core.quick_load import (
    QUICK_OPERATIONS,
    BoundOrg,
    QuickCheck,
    QuickContext,
    QuickLoadStrictPrivacyError,
    QuickTarget,
)
from dataloaderpp.core.reconcile import ErrorGroup
from dataloaderpp.core.registry import ExpectedType
from dataloaderpp.core.routing import BudgetState, estimate_cost
from dataloaderpp.core.schema import FieldInfo, GlobalDescribe, ObjectDescribe
from dataloaderpp.engines.parent_keys import (
    RECORD_ID,
    parent_key_choices,
    suggest_parent_key,
)
from dataloaderpp.ui.mapping_view import FINDING_WORDS

#: The five steps' names, in order (QL-01).
STEP_NAMES: Final = ("Target", "File", "Mapping", "Check", "Approve and run")
#: The operations Quick Load offers, in the order the page lists them (QL-02).
OPERATIONS: Final = tuple(op for op in Operation if op in QUICK_OPERATIONS)
API_WORDS: Final = {Adapter.COLLECTIONS: "REST Collections", Adapter.BULK2: "Bulk API 2.0"}
NOT_MAPPED: Final = "Not mapped"
READINESS_WORDS: Final = {
    Readiness.PASS_LOCAL: "Ready",
    Readiness.WARNING: "Warnings",
    Readiness.UNKNOWN: "Not fully checked",
    Readiness.BLOCKED: "Blocked",
}
#: Run stays off with this reason when the window has no load runner.
NO_RUNNER: Final = (
    "Sending to Salesforce isn't connected in this window yet: the load run arrives in a "
    "later intent. The plan above is drafted; nothing is approved or sent."
)
SENT_NOTE: Final = "Closing the app won't stop the job once it is sent; Jobs shows the outcome."
APPROVAL_NOTE: Final = (
    "Approval is tied to this plan hash. Any change to the file, mapping, settings or target "
    "cancels it."
)
STRICT_TITLE: Final = "Strict privacy"
STRICT_TEXT: Final = (
    "This workspace is in strict privacy mode, so Quick Load won't run. Use the workbench "
    "with a masking policy."
)
READ_ONLY_TITLE: Final = "Read-only environment"
READ_ONLY_TEXT: Final = (
    "This environment is read-only, so nothing can be written to it. Change Writes to "
    "Allowed in Environments to load it, or pick another environment in the tree."
)
#: INT-148, board 45: production loads like any other verified org, after this box.
PRODUCTION_ACK: Final = "I understand this is a production load"
PRODUCTION_ACK_NOTE: Final = (
    "{rows} {object} records in {environment} will be created or changed. Some rows can "
    "save while others fail."
)
NOT_BOUND: Final = "This environment has no saved sign-in yet. Connect it first, then try again."
UNKNOWN_USER: Final = "unknown user"
#: INT-069: the on-screen confirm for results the check could not settle.
UNKNOWN_NOTE: Final = (
    "Nothing here blocks the load, but these results are not known. Salesforce may still "
    "refuse some of these rows when they are sent."
)
UNKNOWN_ACCEPT: Final = "I've read these and want to plan the load with them"
UNKNOWN_CONTINUE: Final = "Continue with unknown results"
WAIT_WORKSPACE: Final = "Quick Load is busy. It opens the workspace you picked when this step ends."
SET_ASIDE_WORKSPACE: Final = (
    "The workspace changed while the {step} ran, so its result was set aside. "
    "Quick Load now shows the workspace you picked."
)
SET_ASIDE_ENVIRONMENT: Final = (
    "The tree's environment changed while the check ran, so its result was set aside. "
    "Run the check again before you approve."
)
#: What the Load step calls the table Validate hands on (INT-088).
VALIDATED_SOURCE: Final = "Validated clean rows"

RUN_MOVED: Final = (
    "Quick Load now shows the workspace you picked. That job stays on the Jobs page of "
    "the workspace it ran in."
)


def stale_checks(newest: int) -> str:
    """A plan opened from Validate whose mapping has a newer saved version (INT-097)."""
    return f"Mapping v{newest} was saved after these checks. Run the checks again on Validate."


REVIEW_ERRORS: Final = "Review errors in Job history shows each row."


def failure_line(groups: Sequence[ErrorGroup], failed: int) -> str:
    """A failed run's top error and field (INT-098): the largest group, as Jobs groups
    them, so the reason shows without `dlpp job errors`. Empty when nothing failed."""
    if failed <= 0:
        return ""
    if not groups:
        return REVIEW_ERRORS
    top = groups[0]
    what = f"with {top.code}" if top.code else "with no error code"
    where = f" on {top.field}" if top.field else ""
    if top.rows >= failed:
        return f"All {failed:,} failed {what}{where}. {REVIEW_ERRORS}"
    if top.rows * 2 > failed:
        count = "row" if top.rows == 1 else "rows"
        return f"Most failed {what}{where} ({top.rows:,} {count}). {REVIEW_ERRORS}"
    return f"{top.rows:,} of {failed:,} failed {what}{where}, the largest group. {REVIEW_ERRORS}"


class StepIndex(IntEnum):
    TARGET = 0
    FILE = 1
    MAP = 2
    CHECK = 3
    RUN = 4


class Tone(IntEnum):
    """How a line reads: the page maps each to a chip tone."""

    SUCCESS = 0
    INFO = 1
    WARNING = 2
    DANGER = 3
    NEUTRAL = 4


TONE_NAMES: Final = {
    Tone.SUCCESS: "success",
    Tone.INFO: "info",
    Tone.WARNING: "warning",
    Tone.DANGER: "danger",
    Tone.NEUTRAL: "neutral",
}


BUDGET_WORDS: Final = {
    BudgetState.WITHIN: "Available",
    BudgetState.WARNING: "Near the limit",
    BudgetState.BLOCKED: "Over the limit",
    BudgetState.NOT_CHECKED: "Not checked",
}
LINE_TONES: Final = {
    LineState.INFO: Tone.INFO,
    LineState.WARNING: Tone.WARNING,
    LineState.BLOCKED: Tone.DANGER,
    LineState.NOT_CHECKED: Tone.NEUTRAL,
}


LINE_WORDS: Final = {
    LineState.INFO: "Info",
    LineState.WARNING: "Warning",
    LineState.BLOCKED: "Blocks",
    LineState.NOT_CHECKED: "Not checked",
}


class SchemaPort(Protocol):
    def objects(self) -> GlobalDescribe: ...
    def describe(self, object_name: str) -> ObjectDescribe: ...


@dataclass(frozen=True, slots=True)
class QuickSession:
    """One environment as Quick Load reads it. Offline: the cached schema only. Connected:
    fresh describes, the router and advisor over ``/limits``, the record finder for the
    lookup checks, and the verified binding the plan is frozen against."""

    schema: SchemaPort
    routing: RoutingService
    advisor: AdvisorService
    bound: BoundOrg | None = None
    finder: TargetChecks | None = None


#: (environment ID, connected) to the session, or None when the environment was never
#: bound. Connected signs in; the page calls it off the window's thread.
QuickPort = Callable[[str, bool], QuickSession | None]


class LoadRunner(Protocol):
    """Sends a started job's batches and returns one line on how it went."""

    def __call__(self, workspace_id: str, job: JobRecord, *, active_client: str | None) -> str: ...


@dataclass(frozen=True, slots=True)
class StepView:
    number: int
    name: str
    state: str  # "done", "current" or "todo"


@dataclass(frozen=True, slots=True)
class Blocked:
    """A refusal shown as its own state, not an error."""

    kind: str  # "read_only" or "strict"
    title: str
    text: str


@dataclass(frozen=True, slots=True)
class MapRow:
    source: str
    target: str
    mapped: bool
    #: INT-116: how a lookup row finds its parent ("Record ID", "Account: Legacy Key");
    #: empty on a row that isn't a lookup.
    parent: str = ""


@dataclass(frozen=True, slots=True)
class Tile:
    key: str
    caption: str
    value: str
    tone: Tone


@dataclass(frozen=True, slots=True)
class SummaryLine:
    caption: str
    value: str


@dataclass(frozen=True, slots=True)
class Safeguard:
    text: str
    tone: Tone


@dataclass(frozen=True, slots=True)
class ApprovalView:
    """Step 5: what will run, what guards it, and what to type."""

    summary: tuple[SummaryLine, ...]
    #: One plain sentence on what Run does (INT-074).
    execution: str
    safeguards: tuple[Safeguard, ...]
    settings: tuple[str, ...]
    warnings: tuple[str, ...]
    phrase: str
    run_label: str
    can_run: bool
    reason: str
    #: INT-148: a production target; the approval needs PRODUCTION_ACK ticked first.
    production: bool = False
    #: PRODUCTION_ACK_NOTE filled in; empty when not production.
    production_note: str = ""


def approver() -> str:
    """The operating-system user name, as `dlpp plan approve` records it."""
    try:
        name = getpass.getuser().strip()
    except OSError, KeyError, ImportError:
        return UNKNOWN_USER
    return name[:200] if name else UNKNOWN_USER


def _short(label: str) -> str:
    """An environment's own name from the tree's breadcrumb (client / family / name)."""
    return label.rsplit(" / ", 1)[-1]


def _plural(count: int, noun: str) -> str:
    return f"{count:,} {noun}" if count == 1 else f"{count:,} {noun}s"


@dataclass(slots=True)
class _State:
    environment_id: str | None = None
    environment_label: str = ""
    step: StepIndex = StepIndex.TARGET
    target: QuickTarget | None = None
    context: QuickContext | None = None
    describe: ObjectDescribe | None = None
    table: Artifact | None = None
    file_name: str = ""
    columns: tuple[str, ...] = ()
    mapping: Mapping | None = None
    mapping_version: int | None = None
    session: QuickSession | None = None
    check: QuickCheck | None = None
    request: PlanRequest | None = None
    plan: PlanView | None = None
    job: JobRecord | None = None
    outcome: str = ""
    blocked: Blocked | None = None
    #: INT-088: the load came from Validate, and how many rows the clean table left out.
    from_validate: bool = False
    excluded: int = 0


class QuickLoadPresenter:
    """The five steps of Quick Load for one workspace (GUI-01)."""

    def __init__(
        self,
        service: QuickLoadService,
        port: QuickPort,
        *,
        runner: LoadRunner | None = None,
        settings: LoadSettings | None = None,
        user: Callable[[], str] = approver,
    ) -> None:
        self._service = service
        self._port = port
        self._runner = runner
        self._settings = settings if settings is not None else LoadSettings()
        self._user = user
        self._workspace_id: str | None = None
        self._client: str | None = None
        self._tree: tuple[str | None, str] = (None, "")
        self._s = _State()
        #: Parents' cached describes for Match parent by, None where the cache has none.
        self._parents: dict[str, ObjectDescribe | None] = {}

    # -- where -------------------------------------------------------------------------

    @property
    def workspace_id(self) -> str | None:
        return self._workspace_id

    @property
    def client_id(self) -> str | None:
        return self._client

    @property
    def has_runner(self) -> bool:
        return self._runner is not None

    def set_workspace(self, workspace_id: str | None, client_id: str | None) -> None:
        """A new workspace starts a new load on the tree's environment."""
        if workspace_id == self._workspace_id and client_id == self._client:
            return
        self._workspace_id, self._client = workspace_id, client_id
        self.start_over()

    def set_environment(self, environment_id: str | None, label: str) -> bool:
        """The tree's environment. Before a target is chosen it becomes the load's; after,
        the load stays where it is (ENV-08). True when the load took it."""
        self._tree = (environment_id, label)
        if self._s.target is not None:
            return False
        self._s.environment_id, self._s.environment_label = environment_id, label
        self._s.blocked = None
        return True

    @property
    def environment_label(self) -> str:
        return self._s.environment_label

    @property
    def load_environment_id(self) -> str | None:
        """The environment this load is on (the tree's until a target is chosen)."""
        return self._s.environment_id

    @property
    def tree_note(self) -> str:
        """Said when the tree shows another environment than the open load's."""
        tree_id, tree_label = self._tree
        if self._s.target is None or tree_id in (None, self._s.environment_id):
            return ""
        return (
            f"The tree now shows {tree_label}. This load stays on "
            f"{self._s.environment_label}; start over to load somewhere else."
        )

    def start_over(self) -> None:
        self._s = _State(environment_id=self._tree[0], environment_label=self._tree[1])

    # -- the stepper ---------------------------------------------------------------------

    @property
    def step(self) -> StepIndex:
        return self._s.step

    def steps(self) -> tuple[StepView, ...]:
        current = self._s.step
        return tuple(
            StepView(
                index + 1,
                name,
                "done" if index < current else "current" if index == current else "todo",
            )
            for index, name in enumerate(STEP_NAMES)
        )

    @property
    def blocked(self) -> Blocked | None:
        return self._s.blocked

    def context_text(self) -> str:
        """The breadcrumb, type and org line every step shows (QL-01)."""
        if self._s.context is not None:
            return self._s.context.text
        if self._s.environment_id is None:
            return "Pick a target environment in the tree."
        try:
            return self._service.context(self._s.environment_id).text
        except DataLoaderError:
            return self._s.environment_label

    def back(self) -> None:
        """One step back. Leaving the approval or the check voids the drafted plan; going
        back to the target lets a new one be chosen."""
        s = self._s
        if s.step is StepIndex.TARGET:
            return
        s.step = StepIndex(s.step - 1)
        if s.step <= StepIndex.MAP:
            s.check, s.request, s.plan, s.session = None, None, None, None
        if s.step <= StepIndex.FILE:
            s.mapping_version = None
        if s.step is StepIndex.TARGET:
            s.target, s.context, s.describe = None, None, None
            s.table, s.file_name, s.columns, s.mapping = None, "", (), None
            s.environment_id, s.environment_label = self._tree
            s.blocked = None

    # -- step 1: target ------------------------------------------------------------------

    def _offline(self) -> QuickSession:
        environment_id = self._s.environment_id
        if environment_id is None:
            raise QuickLoadUiError("Pick a target environment in the tree first.")
        session = self._port(environment_id, False)
        if session is None:
            raise QuickLoadUiError(NOT_BOUND)
        return session

    def objects(self) -> tuple[str, ...]:
        """The object names the cached schema knows, for the object box; empty offline."""
        try:
            listing = self._offline().schema.objects()
        except DataLoaderError:
            return ()
        return tuple(sorted(item.name for item in listing.objects))

    def key_fields(self, object_name: str) -> tuple[str, ...]:
        """The object's external ID fields, for an upsert's key."""
        if not object_name:
            return ()
        try:
            describe = self._offline().schema.describe(object_name)
        except DataLoaderError:
            return ()
        return tuple(item.name for item in describe.fields if item.external_id)

    def choose_target(self, object_name: str, operation: Operation, key: str | None) -> bool:
        """Step 1. True when the load moves on to the file. A production target and strict
        privacy become blocked states; other refusals raise for the page to word."""
        s = self._s
        if self._workspace_id is None:
            raise QuickLoadUiError("Open a workspace first.")
        name = object_name.strip()
        if not name:
            raise QuickLoadUiError("Type the object to load, such as Contact.")
        session = self._offline()
        assert s.environment_id is not None  # noqa: S101 - _offline checked it
        describe = session.schema.describe(name)
        target = QuickTarget(
            s.environment_id,
            describe.name,
            operation,
            key if operation is Operation.UPSERT and key else None,
        )
        try:
            context = self._service.target(
                self._workspace_id, target, describe, active_client=self._client
            )
        except EnvironmentReadOnlyError:
            s.blocked = Blocked("read_only", READ_ONLY_TITLE, READ_ONLY_TEXT)
            return False
        except QuickLoadStrictPrivacyError:
            s.blocked = Blocked("strict", STRICT_TITLE, STRICT_TEXT)
            return False
        s.blocked = None
        s.target, s.context, s.describe = target, context, describe
        s.step = StepIndex.FILE
        return True

    @property
    def target(self) -> QuickTarget | None:
        return self._s.target

    # -- INT-088: plan a validated table -----------------------------------------------

    def plan_validated(
        self, table: Artifact, mapping: Mapping, version: int, *, excluded: int = 0
    ) -> bool:
        """Start a load from Validate's clean rows and the mapping version the checks ran
        against. The target comes from the mapping, and the load waits at the check, where
        Quick Load's check, typed approval and runner take over. True when it reaches the
        check; a production target or strict privacy become blocked states, as in Quick Load.
        """
        if self._workspace_id is None:
            raise QuickLoadUiError("Open a workspace first.")
        self.start_over()
        # A mapping names its operation with the mapping file's own enum; the load takes
        # the loader's, by value.
        operation = Operation(mapping.operation.value)
        if not self.choose_target(mapping.object, operation, mapping.external_id_field):
            return False
        s = self._s
        s.table, s.file_name = table, VALIDATED_SOURCE
        s.columns = self._service.columns(self._workspace_id, table.id, active_client=self._client)
        s.mapping, s.mapping_version = mapping, version
        s.from_validate, s.excluded = True, excluded
        s.step = StepIndex.CHECK
        return True

    @property
    def from_validate(self) -> bool:
        return self._s.from_validate

    def plan_lines(self) -> tuple[SummaryLine, ...]:
        """What a validated load will send, before and after the check (INT-088)."""
        s = self._s
        if s.target is None or s.table is None or s.mapping_version is None:
            return ()
        operation = s.target.operation.value.capitalize()
        on_key = f" on {s.target.external_id_field}" if s.target.external_id_field else ""
        rows = f"{s.table.row_count:,} to send"
        if s.excluded:
            rows += f" · {s.excluded:,} left out, listed in the manifest"
        lines = [
            SummaryLine("Table", f"{s.file_name} · {_plural(s.table.row_count, 'row')}"),
            SummaryLine("Mapping", f"v{s.mapping_version}, pinned to this plan"),
            SummaryLine("Object", f"{s.target.object_name} · {operation}{on_key}"),
            SummaryLine("Rows", rows),
            SummaryLine("Target", _short(s.environment_label) or s.environment_label),
        ]
        if s.check is not None:
            estimate = estimate_cost(s.check.route, self._settings)
            lines.append(
                SummaryLine(
                    "API",
                    f"{API_WORDS[s.check.route.adapter]}, about "
                    f"{_plural(estimate.api_requests, 'request')}",
                )
            )
        if s.plan is not None:
            plan_hash = s.plan.plan.plan_hash
            lines.append(SummaryLine("Plan hash", f"{plan_hash[:4]}…{plan_hash[-4:]}"))
        return tuple(lines)

    # -- step 2: file --------------------------------------------------------------------

    def import_job(self, path: Path) -> Callable[[], Artifact]:
        """The import, captured here and run on a worker."""
        workspace_id, client, service = self._workspace_id, self._client, self._service
        if workspace_id is None or self._s.target is None:
            raise QuickLoadUiError("Choose the target first.")

        def run() -> Artifact:
            return service.import_file(workspace_id, path, active_client=client)

        self._s.file_name = path.name
        return run

    def imported(self, table: Artifact) -> None:
        """The import finished: suggest a mapping and move to step 3."""
        s = self._s
        assert self._workspace_id is not None  # noqa: S101
        assert s.target is not None  # noqa: S101
        assert s.describe is not None  # noqa: S101
        s.table = table
        s.mapping = self._service.suggest(
            self._workspace_id, table.id, s.target, s.describe, active_client=self._client
        )
        self._parents = {}
        s.mapping = self._with_parent_keys(s.mapping)
        s.columns = self._service.columns(self._workspace_id, table.id, active_client=self._client)
        s.mapping_version = None
        s.step = StepIndex.MAP

    @property
    def file_text(self) -> str:
        table = self._s.table
        if table is None:
            return ""
        return f"{self._s.file_name} · {_plural(table.row_count, 'row')}"

    # -- step 3: mapping -----------------------------------------------------------------

    def map_rows(self) -> tuple[MapRow, ...]:
        mapping = self._s.mapping
        if mapping is None:
            return ()
        by_source = {e.source: e for e in mapping.fields if e.source is not None}
        rows: list[MapRow] = []
        for column in self._s.columns:
            entry = by_source.get(column)
            if entry is None:
                rows.append(MapRow(column, NOT_MAPPED, False))
                continue
            rows.append(MapRow(column, entry.target, True, self._parent_words(entry)))
        return tuple(rows)

    # -- Match parent by (INT-116) --------------------------------------------------------

    def _reference(self, target: str) -> FieldInfo | None:
        describe = self._s.describe
        if describe is None:
            return None
        found = next((f for f in describe.fields if f.name.lower() == target.lower()), None)
        return found if found is not None and found.type == "reference" else None

    def _parent(self, name: str) -> ObjectDescribe | None:
        key = name.lower()
        if key not in self._parents:
            try:
                self._parents[key] = self._offline().schema.describe(name)
            except DataLoaderError:
                self._parents[key] = None
        return self._parents[key]

    def _parent_words(self, entry: FieldEntry) -> str:
        info = self._reference(entry.target)
        if info is None:
            return ""
        lookup = entry.lookup
        if lookup is None:
            return "Record ID"
        described = self._parent(lookup.object)
        label = lookup.field
        if described is not None:
            label = next(
                (c.label for c in parent_key_choices(described) if c.field == lookup.field),
                lookup.field,
            )
        return f"{lookup.object}: {label}"

    def parent_choices(self, source: str) -> tuple[tuple[str, str], ...]:
        """(words, value) for a lookup row's Match parent by box: Record ID, then each parent
        object's External ID and ID lookup fields as "Object: Field label". The value is
        "Id" or "Object.Field". Empty when the row isn't a lookup."""
        mapping = self._s.mapping
        entry = next((e for e in mapping.fields if e.source == source), None) if mapping else None
        info = self._reference(entry.target) if entry is not None else None
        if info is None:
            return ()
        found: list[tuple[str, str]] = [("Record ID", RECORD_ID)]
        for name in info.reference_to:
            described = self._parent(name)
            if described is None:
                continue
            for choice in parent_key_choices(described):
                if choice.is_record_id:
                    continue
                words = f"{choice.object}: {choice.label}"
                if choice.advised:
                    words += " · Advisor suggests"
                found.append((words, f"{choice.object}.{choice.field}"))
        return tuple(found)

    def parent_value(self, source: str) -> str:
        """The picked value in ``parent_choices`` for ``source``."""
        mapping = self._s.mapping
        entry = next((e for e in mapping.fields if e.source == source), None) if mapping else None
        if entry is None or entry.lookup is None:
            return RECORD_ID
        return f"{entry.lookup.object}.{entry.lookup.field}"

    def set_parent_key(self, source: str, value: str) -> None:
        """Match ``source``'s parent by ``value``: "Id" or "Object.Field" (INT-116)."""
        s = self._s
        if s.mapping is None:
            return
        lookup = None
        if value != RECORD_ID:
            parent, _dot, key = value.partition(".")
            if not key:
                return
            lookup = Lookup(object=parent, field=key)
        entries = [
            e.model_copy(update={"lookup": lookup})
            if e.source == source and self._reference(e.target) is not None
            else e
            for e in s.mapping.fields
        ]
        s.mapping = s.mapping.model_copy(update={"fields": entries})
        s.mapping_version = None

    def _with_parent_keys(self, mapping: Mapping) -> Mapping:
        """Auto-suggest a parent key where one External ID fits the column's name."""
        entries: list[FieldEntry] = []
        for entry in mapping.fields:
            info = self._reference(entry.target)
            if entry.source is None or entry.lookup is not None or info is None:
                entries.append(entry)
                continue
            parents = {
                name.lower(): described
                for name in info.reference_to
                if (described := self._parent(name)) is not None
            }
            lookup = suggest_parent_key(entry.source, info, parents)
            entries.append(entry if lookup is None else entry.model_copy(update={"lookup": lookup}))
        return mapping.model_copy(update={"fields": entries})

    def map_summary(self) -> str:
        rows = self.map_rows()
        mapped = sum(row.mapped for row in rows)
        return f"{mapped} mapped · {len(rows) - mapped} left out"

    def field_choices(self) -> tuple[str, ...]:
        """The fields a column can fill for this operation, by name."""
        s = self._s
        if s.describe is None or s.target is None:
            return ()
        insert = s.target.operation is Operation.INSERT
        names = [
            item.name
            for item in s.describe.fields
            if (item.createable if insert else (item.updateable or item.external_id))
            or (s.target.external_id_field or "").lower() == item.name.lower()
        ]
        return tuple(sorted(names, key=str.lower))

    def set_field(self, source: str, target: str | None) -> None:
        """Map ``source`` to ``target``, or leave it out with None. A field takes one
        column; the column it had is left out."""
        s = self._s
        if s.mapping is None or source not in s.columns:
            return
        before = next((e for e in s.mapping.fields if e.source == source), None)
        entries = [e for e in s.mapping.fields if e.source != source]
        if target is not None:
            entries = [e for e in entries if e.target.lower() != target.lower()]
            same = before is not None and before.target.lower() == target.lower()
            lookup = before.lookup if same and before is not None else None
            entries.append(FieldEntry(target=target, source=source, lookup=lookup))
        used = {e.source for e in entries}
        if not entries:
            raise QuickLoadUiError("Map at least one column.")
        s.mapping = s.mapping.model_copy(
            update={
                "fields": entries,
                "excluded_sources": [c for c in s.columns if c not in used],
            }
        )
        s.mapping_version = None

    def save_mapping(self) -> int:
        """Save the reviewed mapping as a version and move to the check."""
        s = self._s
        if self._workspace_id is None or s.mapping is None:
            raise QuickLoadUiError("Choose a file first.")
        saved = self._service.save_mapping(
            self._workspace_id, s.mapping, active_client=self._client
        )
        s.mapping_version = saved.version
        s.step = StepIndex.CHECK
        return saved.version

    @property
    def mapping_version(self) -> int | None:
        return self._s.mapping_version

    # -- step 4: check -------------------------------------------------------------------

    def check_job(self) -> Callable[[], tuple[QuickSession, QuickCheck]]:
        """Sign in, then everything the workbench checks, read-only; run on a worker."""
        s = self._s
        workspace_id, client, service, port = (
            self._workspace_id,
            self._client,
            self._service,
            self._port,
        )
        if (
            workspace_id is None
            or s.table is None
            or s.mapping is None
            or s.target is None
            or s.mapping_version is None
        ):
            raise QuickLoadUiError("Save the mapping first.")
        environment_id, table_id, mapping_id = s.environment_id, s.table.id, s.mapping.mapping_id
        version = s.mapping_version
        if s.from_validate:
            newest = service.newest_version(workspace_id, mapping_id, active_client=client)
            if newest is not None and newest > version:
                raise QuickLoadUiError(stale_checks(newest))
        object_name, settings = s.target.object_name, self._settings
        assert environment_id is not None  # noqa: S101

        def run() -> tuple[QuickSession, QuickCheck]:
            session = port(environment_id, True)
            if session is None:
                raise QuickLoadUiError(NOT_BOUND)
            describe = session.schema.describe(object_name)
            check = service.check(
                workspace_id,
                table_id,
                mapping_id,
                describe,
                session.routing,
                session.advisor,
                active_client=client,
                settings=settings,
                finder=session.finder,
                version=version,
            )
            return session, check

        return run

    def checked(self, result: tuple[QuickSession, QuickCheck]) -> bool:
        """The check came back. Ready: draft the plan and move to step 5. Not ready: stay,
        with the reasons. True when the plan is drafted."""
        s = self._s
        session, check = result
        s.session, s.check = session, check
        s.request, s.plan = None, None
        if session.bound is not None and s.environment_id is not None:
            s.context = self._service.context(s.environment_id, session.bound)
        if not check.ready or check.unknowns:
            return False
        return self._plan_and_move_on(accept_unknown=False)

    def drop_check(self) -> None:
        """Set a check's result aside (its context moved while it ran, INT-072): the load
        stays on the check step with no session, check or plan, so approval needs a fresh
        check."""
        s = self._s
        s.session, s.check, s.request, s.plan = None, None, None, None

    @property
    def awaiting_unknown(self) -> bool:
        """The check found nothing blocking but left results unknown, and the plan waits for
        the person to accept them on screen (INT-069)."""
        s = self._s
        return (
            s.check is not None
            and s.check.ready
            and bool(s.check.unknowns)
            and s.plan is None
            and s.step is StepIndex.CHECK
        )

    def unknowns(self) -> tuple[str, ...]:
        check = self._s.check
        return () if check is None else check.unknowns

    def accept_unknown(self) -> bool:
        """The person read the unknown results and confirmed on screen: draft the plan and
        move to step 5. Only while the check waits on that confirm."""
        if not self.awaiting_unknown:
            raise QuickLoadUiError("There is nothing unknown to accept. Run the check first.")
        return self._plan_and_move_on(accept_unknown=True)

    def _plan_and_move_on(self, *, accept_unknown: bool) -> bool:
        s = self._s
        if s.session is None or s.session.bound is None:
            raise QuickLoadUiError(NOT_BOUND)
        self._draft(s.session.bound, accept_unknown=accept_unknown)
        s.step = StepIndex.RUN
        return True

    def _current_request(self, bound: BoundOrg) -> PlanRequest:
        s = self._s
        assert s.table is not None  # noqa: S101
        assert s.target is not None  # noqa: S101
        assert s.mapping is not None  # noqa: S101
        assert s.check is not None  # noqa: S101
        return self._service.request(
            s.table.id, s.target, s.mapping, s.check, bound, self._settings
        )

    def _draft(self, bound: BoundOrg, *, accept_unknown: bool) -> None:
        s = self._s
        assert self._workspace_id is not None  # noqa: S101
        assert s.check is not None  # noqa: S101
        s.request = self._current_request(bound)
        s.plan = self._service.draft_plan(
            self._workspace_id,
            s.request,
            s.check,
            active_client=self._client,
            accept_unknown=accept_unknown,
        )

    @property
    def check(self) -> QuickCheck | None:
        return self._s.check

    def tiles(self) -> tuple[Tile, ...]:
        check = self._s.check
        if check is None:
            return ()
        v = check.validation
        mapping_tone = {
            Readiness.BLOCKED: Tone.DANGER,
            Readiness.WARNING: Tone.WARNING,
            Readiness.UNKNOWN: Tone.WARNING,
        }.get(check.mapping.readiness, Tone.SUCCESS)
        budget_tone = {
            BudgetState.BLOCKED: Tone.DANGER,
            BudgetState.WARNING: Tone.WARNING,
            BudgetState.NOT_CHECKED: Tone.NEUTRAL,
        }.get(check.budget.state, Tone.SUCCESS)
        advice_tone = (
            Tone.DANGER
            if check.advice.blocked
            else Tone.WARNING
            if self._advice_lines(LineState.WARNING)
            else Tone.SUCCESS
        )
        return (
            Tile("mapping", "Mapping", READINESS_WORDS[check.mapping.readiness], mapping_tone),
            Tile("ready", "Rows ready", f"{v.rows_ready + v.rows_warning:,}", Tone.SUCCESS),
            Tile(
                "blocked",
                "Rows blocked",
                f"{v.rows_blocked:,}",
                Tone.DANGER if v.rows_blocked else Tone.NEUTRAL,
            ),
            Tile("api", "API", API_WORDS[check.route.adapter], Tone.INFO),
            Tile("budget", "API budget", BUDGET_WORDS[check.budget.state], budget_tone),
            Tile("advisor", "Load Advisor", self._advice_word(), advice_tone),
        )

    def _advice_lines(self, state: LineState) -> tuple[str, ...]:
        check = self._s.check
        if check is None:
            return ()
        return tuple(line.text for line in check.advice.lines if line.state is state)

    def _advice_word(self) -> str:
        blocks = len(self._advice_lines(LineState.BLOCKED))
        warnings = len(self._advice_lines(LineState.WARNING))
        if not blocks and not warnings:
            return "Clear"
        parts = []
        if blocks:
            parts.append(_plural(blocks, "block"))
        if warnings:
            parts.append(_plural(warnings, "warning"))
        return " · ".join(parts)

    def reasons(self) -> tuple[str, ...]:
        """What blocks the load, then each blocking mapping finding in the mapping page's
        words, so the person knows what to change."""
        check = self._s.check
        if check is None:
            return ()
        findings = tuple(
            f"{FINDING_WORDS.get(f.code, f.code.replace('_', ' ').capitalize())}"
            f"{f': {f.target or f.source}' if f.target or f.source else ''}"
            for f in check.mapping.findings
            if f.readiness is Readiness.BLOCKED
        )
        return (*check.blocking_reasons, *findings)

    def advisor_lines(self) -> tuple[tuple[Tone, str, str, str], ...]:
        """The Load Advisor's summary for this object (QL-08): tone, state word, text and
        rule IDs."""
        check = self._s.check
        if check is None:
            return ()
        return tuple(
            (
                LINE_TONES[line.state],
                LINE_WORDS[line.state],
                line.text,
                " · ".join(dict.fromkeys(source.id for source in line.sources)),
            )
            for line in check.advice.lines
        )

    # -- step 5: approve and run ---------------------------------------------------------

    @property
    def plan(self) -> PlanView | None:
        return self._s.plan

    def run_label(self) -> str:
        s = self._s
        if s.target is None:
            return "Run load"
        return f"Run {s.target.operation.value} on {_short(s.environment_label)}"

    def approval(self) -> ApprovalView | None:
        s = self._s
        if s.plan is None or s.check is None or s.target is None or s.table is None:
            return None
        check, plan = s.check, s.plan.plan
        estimate = estimate_cost(check.route, self._settings)
        operation = s.target.operation.value.capitalize()
        on_key = f" on {s.target.external_id_field}" if s.target.external_id_field else ""
        summary = (
            self.plan_lines()
            if s.from_validate
            else (
                SummaryLine("Object", f"{s.target.object_name} · {operation}{on_key}"),
                SummaryLine("Rows", f"{s.table.row_count:,} to send"),
                SummaryLine(
                    "API",
                    f"{API_WORDS[check.route.adapter]}, about "
                    f"{_plural(estimate.api_requests, 'request')}",
                ),
                SummaryLine("File", f"{s.file_name} · mapping v{s.mapping_version}"),
                SummaryLine("Plan hash", f"{plan.plan_hash[:4]}…{plan.plan_hash[-4:]}"),
            )
        )
        rows = s.table.row_count
        execution = (
            f"{operation} {rows:,} {s.target.object_name} "
            f"{'row' if rows == 1 else 'rows'}{on_key} into {_short(s.environment_label)} with "
            f"{API_WORDS[check.route.adapter]}, in about "
            f"{_plural(estimate.api_requests, 'request')}."
        )
        verified = s.context is not None and s.context.verified
        warnings = check.warnings
        unknowns = check.unknowns
        budget = check.budget.state
        safeguards = (
            Safeguard(
                "Org verified this session" if verified else "Org not verified",
                Tone.SUCCESS if verified else Tone.DANGER,
            ),
            Safeguard(
                "Required fields mapped"
                if check.mapping.readiness is not Readiness.BLOCKED
                else "Mapping blocked",
                Tone.SUCCESS if check.mapping.readiness is not Readiness.BLOCKED else Tone.DANGER,
            ),
            Safeguard(
                "API budget available"
                if budget in (BudgetState.WITHIN, BudgetState.WARNING)
                else "API budget not checked",
                Tone.SUCCESS if budget is BudgetState.WITHIN else Tone.WARNING,
            ),
            Safeguard(
                f"{_plural(len(warnings), 'warning')} to review" if warnings else "No warnings",
                Tone.WARNING if warnings else Tone.SUCCESS,
            ),
            *(
                (Safeguard(f"{_plural(len(unknowns), 'unknown result')} accepted", Tone.WARNING),)
                if unknowns
                else ()
            ),
            Safeguard("Plan frozen", Tone.SUCCESS),
        )
        return ApprovalView(
            summary=summary,
            execution=execution,
            safeguards=safeguards,
            settings=check.settings_lines,
            warnings=(*unknowns, *warnings),
            phrase=s.plan.phrase,
            run_label=self.run_label(),
            can_run=self._runner is not None and s.job is None,
            reason="" if self._runner is not None else NO_RUNNER,
            production=self.production,
            production_note=(
                PRODUCTION_ACK_NOTE.format(
                    rows=f"{rows:,}",
                    object=s.target.object_name,
                    environment=s.environment_label,
                )
                if self.production
                else ""
            ),
        )

    @property
    def production(self) -> bool:
        """Whether the target is production (declared, or verified by its binding), so
        approval asks for PRODUCTION_ACK."""
        plan = self._s.plan
        if plan is not None:
            return self._service.production_load(plan.plan.target_environment_id)
        context = self._s.context
        return context is not None and context.expected_type is ExpectedType.PRODUCTION

    def typed_matches(self, typed: str, *, acknowledged: bool = False) -> bool:
        """Whether Run can be pressed: the code matches and, for production, the box is
        ticked. The service checks both again."""
        plan = self._s.plan
        if plan is None or (self.production and not acknowledged):
            return False
        return confirmation_matches(typed, plan.phrase)

    def approve_and_start(self, typed: str, *, production_acknowledged: bool = False) -> JobRecord:
        """Approve by the typed code (and, for production, the ticked acknowledgement), then
        start the job against a plan request rebuilt from the binding the session holds now.
        Both go through the service, which refuses a wrong code, a missing acknowledgement
        or a changed plan."""
        s = self._s
        if self._runner is None:
            raise QuickLoadUiError(NO_RUNNER)
        if self._workspace_id is None or s.plan is None or s.session is None:
            raise QuickLoadUiError("Run the check first.")
        if s.session.bound is None:
            raise QuickLoadUiError(NOT_BOUND)
        self._service.approve(
            self._workspace_id,
            s.plan.plan.id,
            typed=typed,
            approved_by=self._user(),
            active_client=self._client,
            production_acknowledged=production_acknowledged,
        )
        current = self._current_request(s.session.bound)
        s.job = self._service.start(
            self._workspace_id, s.plan.plan.id, current, active_client=self._client
        )
        return s.job

    def run_job(self) -> Callable[[], str]:
        """The started job handed to the runner, on a worker."""
        runner, workspace_id, client, job = (
            self._runner,
            self._workspace_id,
            self._client,
            self._s.job,
        )
        if runner is None or workspace_id is None or job is None:
            raise QuickLoadUiError(NO_RUNNER)

        def run() -> str:
            return runner(workspace_id, job, active_client=client)

        return run

    def ran(self, outcome: str) -> None:
        self._s.outcome = outcome

    @property
    def job(self) -> JobRecord | None:
        return self._s.job

    @property
    def outcome(self) -> str:
        return self._s.outcome


class QuickLoadUiError(DataLoaderError):
    """A step the page can't take yet, worded for the person."""

    code = "quick_load_step"

    def __init__(self, message: str) -> None:
        super().__init__(message)


def operation_choices() -> Sequence[Operation]:
    return OPERATIONS


__all__ = [
    "API_WORDS",
    "APPROVAL_NOTE",
    "NOT_BOUND",
    "NOT_MAPPED",
    "NO_RUNNER",
    "OPERATIONS",
    "PRODUCTION_ACK",
    "PRODUCTION_ACK_NOTE",
    "READ_ONLY_TEXT",
    "READ_ONLY_TITLE",
    "REVIEW_ERRORS",
    "SENT_NOTE",
    "STEP_NAMES",
    "STRICT_TEXT",
    "STRICT_TITLE",
    "TONE_NAMES",
    "UNKNOWN_ACCEPT",
    "UNKNOWN_CONTINUE",
    "UNKNOWN_NOTE",
    "ApprovalView",
    "Blocked",
    "LoadRunner",
    "MapRow",
    "QuickLoadPresenter",
    "QuickLoadUiError",
    "QuickPort",
    "QuickSession",
    "Safeguard",
    "StepIndex",
    "StepView",
    "SummaryLine",
    "Tile",
    "Tone",
    "approver",
    "failure_line",
    "operation_choices",
]
