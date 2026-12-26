"""The Query page presenter (INT-025, §9.2, mockup 05, GUI-01, GUI-05).

Qt-free: every word the SOQL workbench shows, and every rule behind a click, lives here.
The page in ``query_page.py`` only draws what this presenter holds and runs ``run`` on a
worker thread.

The presenter opens one session per environment, through the ``connect`` port the
composition root gives it (a saved ``dlpp login`` sign-in in the MVP window). Production is
said in words. Query text stays in this presenter's memory only: history is never written
to disk, and nothing here logs a literal.

INT-123 (boards 26 and 27): Run as Bulk job, offered on the row-cap message and in the
Run menu, never automatically. ``review_bulk`` gathers what the confirm panel shows (the
Bulk gate's refusal, the scope, today's Bulk query job budget and the chunking hint)
before any job exists; ``start_bulk`` runs the job through the Bulk query service on a
worker thread, and the progress card, the done line and the facts are worded here.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Final, Protocol

from dataloaderpp.core.bulk_query import (
    QueryJob,
    QueryJobAbortedError,
    QueryJobState,
    QueryOperation,
    QueryRequest,
    chunking_hint,
)
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.exports import ExportFormat
from dataloaderpp.core.models import Artifact
from dataloaderpp.core.preview import GridPage, GridQuery
from dataloaderpp.core.routing import Allocation, OrgLimits
from dataloaderpp.core.schema import GlobalDescribe, ObjectDescribe
from dataloaderpp.core.soql import (
    BULK_ACTION,
    DEFAULT_ROW_CAP,
    REST_BATCH,
    QueryResult,
    QueryScope,
    SoqlCancelledError,
    bulk_refusal,
    parse_select,
    without_order_by,
)

if TYPE_CHECKING:
    from dataloaderpp.application.bulk_query import QueryExport, QueryProgress

PAGE_SIZE: Final = 100
HISTORY_SIZE: Final = 20
READ_ONLY: Final = "Only SELECT queries run here."
NO_ENVIRONMENT: Final = "Pick an environment in the left panel to run queries against it."
NO_WORKSPACE: Final = "Open a workspace to keep results or export them."
SIGN_IN_HINT: Final = "Sign in with dlpp login, then pick the environment again."
VALID: Final = "✓ Valid SELECT"
EMPTY: Final = "Type a SELECT query, then press Check or Run."
CANCELLED: Final = "Run cancelled. Nothing was kept."
EXPORT_FORMATS: Final = ("Parquet", "CSV")
_FORMATS: Final = {"Parquet": ExportFormat.PARQUET, "CSV": ExportFormat.CSV}
#: Board 26's confirm panel and board 27's states.
BULK_TITLE: Final = "Run as a Bulk query job"
BULK_ABOUT: Final = (
    "Salesforce reads the rows in the background and DataLoader++ fetches the files. "
    "Read only: a Bulk query never writes."
)
BULK_COST: Final = "This job uses 1. Query calls are not used."
BULK_LEAVE: Final = "You can leave this page while it runs. Cancel stops the job at Salesforce."
BULK_REFUSED_TITLE: Final = "Bulk query can't run this query"
BULK_REFUSES: Final = (
    "Other things Bulk refuses: OFFSET, TYPEOF, FIELDS(), child subqueries, address and "
    "location fields."
)
BULK_KEPT: Final = (
    "The rows are kept as a workspace table, as a normal run's result is. Grid shows the first 100."
)
#: A Bulk job's table stays in the workspace it ran in (review fix).
OTHER_WORKSPACE: Final = "This Bulk result was kept in another workspace."
BULK_STAGES: Final = ("Created", "Accepted", "In progress", "Fetching files", "Done")
BULK_CANCELLED: Final = (
    "You cancelled the Bulk query job, so it was stopped in Salesforce. Nothing was kept."
)
NO_BULK: Final = "This sign-in can't run Bulk query jobs."
_COMPOUND_TYPES: Final = frozenset({"address", "location"})


class SchemaPort(Protocol):
    def objects(self) -> GlobalDescribe: ...
    def describe(self, object_name: str) -> ObjectDescribe: ...


class WorkbenchPort(Protocol):
    @property
    def row_cap(self) -> int: ...
    def check(self, text: str, *, include_deleted: bool) -> QueryScope: ...
    def run(
        self, text: str, *, include_deleted: bool, cancelled: Callable[[], bool] = ...
    ) -> QueryResult: ...
    def open_as_dataset(
        self, workspace_id: str, result: QueryResult, *, active_client: str | None
    ) -> Artifact: ...
    def export(
        self,
        workspace_id: str,
        result: QueryResult,
        path: str,
        fmt: ExportFormat,
        *,
        active_client: str | None,
        overwrite: bool = False,
    ) -> object: ...


class BulkPort(Protocol):
    """The Bulk query service (INT-123)."""

    def run(
        self,
        workspace_id: str,
        request: QueryRequest,
        *,
        active_client: str | None,
        compound_fields: frozenset[str] = ...,
        on_progress: Callable[[QueryProgress], None] | None = ...,
        cancelled: Callable[[], bool] = ...,
    ) -> QueryExport: ...


class LimitsPort(Protocol):
    def read_limits(self) -> OrgLimits: ...


class TablePagePort(Protocol):
    def page(self, query: GridQuery) -> GridPage: ...


class BulkTablesPort(Protocol):
    """Reads and exports the table a Bulk job kept (INT-123)."""

    def open(
        self, workspace_id: str, table_id: str, *, active_client: str | None
    ) -> TablePagePort: ...
    def export(
        self,
        workspace_id: str,
        table_id: str,
        path: str,
        fmt: ExportFormat,
        *,
        active_client: str | None,
    ) -> object: ...


@dataclass(frozen=True, slots=True)
class QuerySession:
    """One environment's read-only workbench, its schema and the org it reads; with the
    Bulk query service, the org's limits and the workspace tables for INT-123."""

    workbench: WorkbenchPort
    schema: SchemaPort
    org_id: str
    bulk: BulkPort | None = None
    limits: LimitsPort | None = None
    tables: BulkTablesPort | None = None


@dataclass(frozen=True, slots=True)
class BulkReview:
    """What board 26's confirm panel shows before any job exists. ``refusal`` is set when
    the Bulk gate refuses the query, and then nothing else was read. ``start_reason`` is
    why Start can't be pressed, or none."""

    text: str
    include_deleted: bool
    object_name: str
    lines: tuple[tuple[str, str], ...] = ()
    refusal: str | None = None
    hint: str | None = None
    can_remove_order: bool = False
    start_reason: str | None = None
    expected_rows: int | None = None
    used_today: int | None = None
    maximum_today: int | None = None
    compound_fields: frozenset[str] = frozenset()

    @property
    def records_text(self) -> str:
        return (
            "includes deleted and archived records"
            if self.include_deleted
            else ("live records only")
        )


@dataclass(frozen=True, slots=True)
class BulkCard:
    """Board 27's running card: the job, which stage it is at and what it has read."""

    job_id: str
    title: str
    stage: int
    lines: tuple[tuple[str, str], ...]
    fraction: float | None


#: Board 44: a strict privacy workspace deletes the ended query job at Salesforce.
DELETE_FAILED_TAIL: Final = ". The job couldn't be deleted at Salesforce, so it is still there"


def _deleted_fact(deleted: bool | None) -> tuple[tuple[str, str], ...]:
    if deleted is None:
        return ()
    if deleted:
        return (("At Salesforce", "Job deleted after the results were saved"),)
    return (("At Salesforce", "Delete failed; the job is still there"),)


@dataclass(slots=True)
class _BulkRun:
    review: BulkReview
    started: float
    #: The workspace (and client) the job keeps its table in, whatever is open later.
    workspace_id: str
    client_id: str | None
    export: QueryExport | None = None
    preview: TablePagePort | None = None
    seconds: float = 0.0
    pk_chunking: bool | None = None


@dataclass(frozen=True, slots=True)
class CheckView:
    """What the valid line and the scope line say, and whether Run may start."""

    valid: str
    scope: str
    runnable: bool


@dataclass(frozen=True, slots=True)
class RunOutcome:
    """A finished run: the scope it checked first and the rows it read."""

    scope: QueryScope
    result: QueryResult


@dataclass(slots=True)
class _State:
    environment_id: str | None = None
    label: str = ""
    production: bool = False
    session: QuerySession | None = None
    error: str | None = None
    connecting: bool = False
    workspace_id: str | None = None
    client_id: str | None = None
    result: QueryResult | None = None
    scope: QueryScope | None = None
    offset: int = 0
    history: list[str] = field(default_factory=list)
    #: Field names read for the explorer so far, in reading order (INT-060 completion).
    fields_read: dict[str, None] = field(default_factory=dict)
    #: The last Bulk query job, once one was started (INT-123); a normal run clears it.
    bulk: _BulkRun | None = None


def _refusal(error: Exception) -> str:
    return f"✗ {error}"


def _cell(value: str | None) -> str:
    return "" if value is None else " ".join(value.replace("\t", " ").splitlines())


def copy_text(columns: tuple[str, ...], rows: list[tuple[str | None, ...]]) -> str:
    """Rows as tab-separated text with a header line, for the clipboard (INT-060). Tabs
    and line breaks inside a value become spaces so each row stays one line."""
    if not rows:
        return ""
    lines = ["\t".join(columns), *("\t".join(_cell(v) for v in row) for row in rows)]
    return "\n".join(lines) + "\n"


def _duration(seconds: float) -> str:
    whole = max(0, round(seconds))
    if whole < 60:
        return f"{whole} s"
    return f"{whole // 60} min {whole % 60:02d} s"


def _chunks(value: bool | None) -> str:
    if value is None:
        return "Not known"
    return "Yes" if value else "No"


def _stage(job: QueryJob) -> int:
    if job.state is QueryJobState.JOB_COMPLETE:
        return 3
    if job.state is QueryJobState.IN_PROGRESS:
        return 2
    if job.state is QueryJobState.UPLOAD_COMPLETE:
        return 1
    return 0


def scope_text(scope: QueryScope) -> str:
    calls = scope.calls
    return (
        f"Scope check: {scope.rows_text()}, {calls} query call{'s' if calls != 1 else ''}, "
        f"{scope.operation_text()}"
    )


class QueryPresenter:
    """The SOQL workbench's words and rules, over a ``connect`` port per environment."""

    def __init__(
        self,
        connect: Callable[[str], QuerySession],
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._connect = connect
        self._clock = clock
        self._state = _State()

    # -- environment and workspace ----------------------------------------------------

    def set_workspace(self, workspace_id: str | None, client_id: str | None) -> None:
        self._state.workspace_id = workspace_id
        self._state.client_id = client_id

    def choose(self, environment_id: str | None, label: str, *, production: bool) -> bool:
        """Show ``environment_id``; True when its session still has to be opened, which the
        page does on a worker thread with ``open_session`` and then ``opened`` (INT-023)."""
        state = self._state
        if environment_id == state.environment_id and (
            state.session or state.error or state.connecting
        ):
            state.label, state.production = label, production
            return False
        state.environment_id, state.label, state.production = environment_id, label, production
        state.session, state.error, state.result, state.offset = None, None, None, 0
        state.scope, state.bulk = None, None
        state.fields_read.clear()
        state.connecting = environment_id is not None
        return state.connecting

    def open_session(self, environment_id: str) -> QuerySession:
        """Sign in and open the read-only session (on a worker thread); raises."""
        return self._connect(environment_id)

    def opened(
        self,
        environment_id: str,
        session: QuerySession | None = None,
        error: BaseException | None = None,
    ) -> bool:
        """Keep a session or a failure's words; False when the page moved on meanwhile."""
        state = self._state
        if environment_id != state.environment_id or not state.connecting:
            return False
        state.connecting = False
        if session is not None:
            state.session = session
        elif isinstance(error, DataLoaderError):
            state.error = str(error)
        elif error is not None:
            state.error = f"Couldn't reach Salesforce ({type(error).__name__})."
        return True

    def set_environment(self, environment_id: str | None, label: str, *, production: bool) -> None:
        """Open a session for ``environment_id`` (once per environment), on this thread; a
        failure is kept as words for the banner."""
        if not self.choose(environment_id, label, production=production):
            return
        assert environment_id is not None  # noqa: S101 - choose said a session is needed
        try:
            self.opened(environment_id, self.open_session(environment_id))
        except (DataLoaderError, OSError) as error:
            self.opened(environment_id, error=error)

    @property
    def connecting(self) -> bool:
        return self._state.connecting

    @property
    def session(self) -> QuerySession | None:
        return self._state.session

    @property
    def connected(self) -> bool:
        return self._state.session is not None

    def banner(self) -> str:
        state = self._state
        if state.environment_id is None:
            return NO_ENVIRONMENT
        if state.connecting:
            return f"Connecting to {state.label}…"
        if state.session is None:
            return f"{state.label}: {state.error or 'not connected.'} {SIGN_IN_HINT}"
        kind = "Production · read-only" if state.production else "Read-only"
        return f"{kind} · {state.label} · org {state.session.org_id}. {READ_ONLY}"

    @property
    def production(self) -> bool:
        return self._state.production and self._state.session is not None

    def environment_label(self) -> str:
        """The environment the page reads, as its breadcrumb (INT-060 title row)."""
        return self._state.label if self._state.environment_id is not None else ""

    def safety(self) -> tuple[str, ...]:
        """The chips beside the title (INT-060): whether this is production, and that the
        page only reads. Empty until a session is open."""
        if self._state.session is None:
            return ()
        return ("Production" if self._state.production else "Not production", "Read-only")

    # -- explorer -----------------------------------------------------------------------

    def objects(self) -> tuple[str, ...]:
        """Queryable object names, sorted; an empty tuple when the describe fails."""
        session = self._state.session
        if session is None:
            return ()
        try:
            described = session.schema.objects()
        except DataLoaderError:
            return ()
        names = (o.name for o in described.objects if o.queryable is not False)
        return tuple(sorted(names, key=str.casefold))

    def fields(self, object_name: str) -> tuple[tuple[str, str], ...]:
        """``object_name``'s fields as (API name, type), or one row saying why not."""
        session = self._state.session
        if session is None:
            return ()
        try:
            described = session.schema.describe(object_name)
        except DataLoaderError as error:
            return ((f"Couldn't read fields: {error}", ""),)
        ordered = sorted(described.fields, key=lambda f: f.name.casefold())
        for item in ordered:
            self._state.fields_read[item.name] = None
        return tuple((f.name, f.type) for f in ordered)

    def known_fields(self) -> tuple[str, ...]:
        """The field names read so far, which the editor offers to complete (INT-060)."""
        return tuple(self._state.fields_read)

    @staticmethod
    def matches(object_name: str, text: str) -> bool:
        return text.strip().casefold() in object_name.casefold()

    @staticmethod
    def starter(object_name: str) -> str:
        return f"SELECT Id FROM {object_name} LIMIT 100"  # noqa: S608 - SOQL text to edit

    # -- check and run ------------------------------------------------------------------

    def validate(self, text: str) -> CheckView:
        """The offline check as the user types: no request is made."""
        if not text.strip():
            return CheckView(EMPTY, "", runnable=False)
        try:
            parse_select(text)
        except DataLoaderError as error:
            return CheckView(_refusal(error), "", runnable=False)
        return CheckView(VALID, "", runnable=self.connected)

    def check(self, text: str, *, include_deleted: bool) -> CheckView:
        """The full check: parse, then one ``SELECT COUNT()`` for the scope line."""
        offline = self.validate(text)
        session = self._state.session
        if offline.valid != VALID or session is None:
            return offline
        try:
            scope = session.workbench.check(text, include_deleted=include_deleted)
        except DataLoaderError as error:
            return CheckView(_refusal(error), "", runnable=False)
        return CheckView(VALID, scope_text(scope), runnable=True)

    def run(self, text: str, *, include_deleted: bool, cancelled: Callable[[], bool]) -> RunOutcome:
        """Check, then read up to the row cap. Called on a worker thread; raises the
        workbench's errors for ``failed`` to word."""
        session = self._state.session
        if session is None:
            raise DataLoaderError(SIGN_IN_HINT)
        bench = session.workbench
        scope = bench.check(text, include_deleted=include_deleted)
        result = bench.run(text, include_deleted=include_deleted, cancelled=cancelled)
        return RunOutcome(scope=scope, result=result)

    def finished(self, text: str, outcome: RunOutcome) -> None:
        self._state.result, self._state.offset = outcome.result, 0
        self._state.scope, self._state.bulk = outcome.scope, None
        self._remember(text)

    def _remember(self, text: str) -> None:
        history = self._state.history
        if text in history:
            history.remove(text)
        history.insert(0, text)
        del history[HISTORY_SIZE:]

    @staticmethod
    def failed(error: BaseException) -> str:
        if isinstance(error, SoqlCancelledError):
            return CANCELLED
        if isinstance(error, DataLoaderError):
            return _refusal(error)
        return f"✗ The query stopped unexpectedly ({type(error).__name__})."

    def history(self) -> tuple[str, ...]:
        return tuple(self._state.history)

    # -- Run as Bulk job (INT-123) ----------------------------------------------------------

    def bulk_offer(self) -> str | None:
        """The row-cap message under a capped result, beside its Run as Bulk job… button
        (board 26), or none when the last run wasn't capped."""
        state = self._state
        result = state.result
        if result is None or not result.capped or state.bulk is not None:
            return None
        cap = state.session.workbench.row_cap if state.session else DEFAULT_ROW_CAP
        calls = max(1, math.ceil(result.total_size / REST_BATCH))
        return (
            f"The result stopped at the row cap of {cap:,}, so it isn't complete. A Bulk query "
            f"job reads every row and costs 1 Bulk query job instead of {calls:,} query "
            f"call{'s' if calls != 1 else ''}."
        )

    def _compound(self, session: QuerySession, object_name: str) -> frozenset[str]:
        try:
            described = session.schema.describe(object_name)
        except DataLoaderError:
            return frozenset()
        return frozenset(
            f.name.casefold() for f in described.fields if f.type.casefold() in _COMPOUND_TYPES
        )

    def _budget(self, session: QuerySession) -> tuple[str, int | None, int | None]:
        if session.limits is None:
            return "Couldn't read today's Bulk query job budget.", None, None
        try:
            found = session.limits.read_limits().get(Allocation.DAILY_BULK_V2_QUERY_JOBS)
        except DataLoaderError, OSError:
            found = None
        if found is None:
            return "Couldn't read today's Bulk query job budget.", None, None
        used = max(0, found.maximum - found.remaining)
        return f"Bulk query jobs today: {used:,} of {found.maximum:,} used", used, found.maximum

    def review_bulk(self, text: str, *, include_deleted: bool) -> BulkReview:
        """What the confirm panel shows (on a worker thread): the Bulk gate first, so a
        refused query reads nothing more and costs no job; then the scope's count call,
        today's job budget and the chunking hint. Raises for a query that isn't valid."""
        session = self._state.session
        if session is None:
            raise DataLoaderError(SIGN_IN_HINT)
        statement = parse_select(text)
        compound = self._compound(session, statement.object_name)
        base = BulkReview(
            text=statement.text,
            include_deleted=include_deleted,
            object_name=statement.object_name,
            compound_fields=compound,
        )
        refusal = bulk_refusal(statement.text, compound)
        if refusal is not None:
            return replace(base, refusal=refusal)
        scope = session.workbench.check(statement.text, include_deleted=include_deleted)
        budget, used, maximum = self._budget(session)
        lines = (
            ("Object", statement.object_name),
            ("Rows", scope.rows_text()),
            ("Records", base.records_text),
            ("Result", "workspace table"),
            ("API budget", budget),
        )
        reason: str | None = None
        if self._state.workspace_id is None:
            reason = NO_WORKSPACE
        elif session.bulk is None:
            reason = NO_BULK
        elif used is not None and maximum is not None and used >= maximum:
            reason = (
                f"No Bulk query jobs are left today ({used:,} of {maximum:,} used). Salesforce "
                "counts them over the last 24 hours."
            )
        return replace(
            base,
            lines=lines,
            hint=chunking_hint(
                ordered=statement.ordered,
                limited=statement.limit is not None,
                expected_rows=scope.expected_rows,
            ),
            can_remove_order=statement.ordered,
            start_reason=reason,
            expected_rows=scope.expected_rows,
            used_today=used,
            maximum_today=maximum,
        )

    @staticmethod
    def remove_order_by(text: str) -> str:
        """Board 26's Remove ORDER BY: the query with its ORDER BY clause taken out."""
        return without_order_by(text)

    def start_bulk(
        self,
        review: BulkReview,
        *,
        on_progress: Callable[[QueryProgress], None],
        cancelled: Callable[[], bool],
    ) -> QueryExport:
        """Run the reviewed query as a Bulk query job (on a worker thread) and keep its
        result as a workspace table; raises the service's errors for ``bulk_failed``."""
        state = self._state
        session = state.session
        if review.refusal is not None or review.start_reason is not None:
            raise DataLoaderError(review.refusal or review.start_reason or NO_BULK)
        if session is None or session.bulk is None or state.workspace_id is None:
            raise DataLoaderError(NO_BULK if session is not None else SIGN_IN_HINT)
        bulk = _BulkRun(
            review=review,
            started=self._clock(),
            workspace_id=state.workspace_id,
            client_id=state.client_id,
        )
        state.bulk = bulk
        operation = QueryOperation.QUERY_ALL if review.include_deleted else QueryOperation.QUERY
        return session.bulk.run(
            bulk.workspace_id,
            QueryRequest(soql=review.text, operation=operation),
            active_client=bulk.client_id,
            compound_fields=review.compound_fields,
            on_progress=on_progress,
            cancelled=cancelled,
        )

    def open_bulk_table(self, export: QueryExport) -> TablePagePort | None:
        """Read the kept table for the grid (on the same worker thread), or none."""
        state = self._state
        session, bulk = state.session, state.bulk
        if export.table is None or session is None or session.tables is None or bulk is None:
            return None
        return session.tables.open(bulk.workspace_id, export.table.id, active_client=bulk.client_id)

    def bulk_card(self, progress: QueryProgress) -> BulkCard:
        """Board 27's running card for one progress report."""
        bulk = self._state.bulk
        review = bulk.review if bulk is not None else None
        job = progress.job
        if bulk is not None and job.pk_chunking is not None:
            bulk.pk_chunking = job.pk_chunking
        records = job.records_processed
        expected = review.expected_rows if review is not None else None
        fraction = min(1.0, records / expected) if expected else None
        running = self._clock() - bulk.started if bulk is not None else 0.0
        lines: list[tuple[str, str]] = [
            ("Records so far", f"{records:,}"),
            ("Running for", _duration(running)),
            ("Split into chunks", _chunks(bulk.pk_chunking if bulk else job.pk_chunking)),
        ]
        if progress.next_check is not None:
            lines.append(("Next check", f"in {_duration(progress.next_check)}"))
        if progress.pages:
            lines.append(("Files fetched", f"{progress.pages:,}"))
        title = "Bulk query job"
        if review is not None:
            title = f"Bulk query job: {review.object_name}, {_records_short(review)}"
        return BulkCard(
            job_id=job.id,
            title=title,
            stage=_stage(job),
            lines=tuple(lines),
            fraction=fraction,
        )

    def bulk_finished(self, export: QueryExport, preview: TablePagePort | None = None) -> str:
        """Keep a finished job as the result shown, and return board 27's done line."""
        state = self._state
        bulk = state.bulk
        if bulk is None:
            raise DataLoaderError(NO_BULK)
        bulk.export, bulk.preview = export, preview
        bulk.seconds = self._clock() - bulk.started
        if export.pk_chunking is not None:
            bulk.pk_chunking = export.pk_chunking
        state.result, state.scope, state.offset = None, None, 0
        self._remember(bulk.review.text)
        return self.bulk_done_text(bulk)

    @staticmethod
    def bulk_done_text(bulk: _BulkRun) -> str:
        export = bulk.export
        if export is None:
            return "Results"
        tail = DELETE_FAILED_TAIL if export.remote_deleted is False else ""
        if not export.rows:
            return f"Done: the job found no rows, {_duration(bulk.seconds)}{tail}"
        files = f"{export.pages:,} file{'s' if export.pages != 1 else ''}"
        rows = f"{export.rows:,} row{'s' if export.rows != 1 else ''}"
        return f"Done: {rows} in {files}, {_duration(bulk.seconds)}{tail}"

    def bulk_table(self) -> str | None:
        """The table the last Bulk job kept, for Open as dataset, or none."""
        bulk = self._state.bulk
        if bulk is None or bulk.export is None or bulk.export.table is None:
            return None
        return bulk.export.table.id

    @property
    def bulk_ran(self) -> bool:
        bulk = self._state.bulk
        return bulk is not None and bulk.export is not None

    def _bulk_facts(self, bulk: _BulkRun) -> tuple[tuple[str, str], ...]:
        export = bulk.export
        assert export is not None  # noqa: S101 - callers check it
        review = bulk.review
        jobs = "1"
        if review.used_today is not None and review.maximum_today is not None:
            jobs = f"1 ({review.used_today + 1:,} of {review.maximum_today:,} today)"
        return (
            ("Object", review.object_name),
            ("Run as", "Bulk query job"),
            ("Bulk job", export.job_id),
            ("Rows read", f"{export.rows:,}"),
            ("Files", f"{export.pages:,}"),
            ("Records", review.records_text),
            ("Bulk query jobs", jobs),
            ("Split into chunks", _chunks(bulk.pk_chunking)),
            ("Time", _duration(bulk.seconds)),
            *_deleted_fact(export.remote_deleted),
        )

    def _export_bulk(self, bulk: _BulkRun, path: str, fmt: str) -> str:
        state = self._state
        export = bulk.export
        session = state.session
        if export is None or export.table is None:
            raise DataLoaderError("The job found no rows, so there is nothing to export.")
        if session is None or session.tables is None:
            raise DataLoaderError(NO_WORKSPACE)
        if bulk.workspace_id != state.workspace_id:
            raise DataLoaderError(OTHER_WORKSPACE)
        session.tables.export(
            bulk.workspace_id, export.table.id, path, _FORMATS[fmt], active_client=bulk.client_id
        )
        return f"Exported {export.rows:,} rows as {fmt}, with a manifest beside it."

    @staticmethod
    def bulk_failed(error: BaseException, *, cancelled: bool) -> str:
        """Words for a Bulk job that stopped: a cancel, a refusal or anything else."""
        if cancelled and isinstance(error, QueryJobAbortedError):
            return BULK_CANCELLED
        if isinstance(error, DataLoaderError):
            return _refusal(error)
        return f"✗ The Bulk query job stopped unexpectedly ({type(error).__name__})."

    # -- results ------------------------------------------------------------------------

    @property
    def result(self) -> QueryResult | None:
        return self._state.result

    def results_title(self) -> str:
        bulk = self._state.bulk
        if bulk is not None and bulk.export is not None:
            return self.bulk_done_text(bulk)
        result = self._state.result
        if result is None:
            return "Results"
        seconds = f"{result.seconds:.1f} s"
        rows = len(result.rows)
        if result.capped:
            return f"Results: first {rows:,} of {result.total_size:,} rows (row cap) in {seconds}"
        return f"Results: {rows:,} row{'s' if rows != 1 else ''} in {seconds}"

    def copy(self, picked: tuple[int, ...]) -> str:
        """The picked rows of the page shown (all of them when none are picked), as text
        for the clipboard (INT-060)."""
        page = self.grid_page()
        if page is None:
            return ""
        chosen = [page.rows[i] for i in sorted(set(picked)) if 0 <= i < len(page.rows)]
        return copy_text(page.columns, chosen or list(page.rows))

    def facts(self) -> tuple[tuple[str, str], ...]:
        """The last run, for the inspector (INT-060): what it read and what it cost."""
        bulk = self._state.bulk
        if bulk is not None and bulk.export is not None:
            return self._bulk_facts(bulk)
        result, scope = self._state.result, self._state.scope
        if result is None or scope is None:
            return ()
        return (
            ("Object", scope.object_name),
            ("Rows read", f"{len(result.rows):,}"),
            ("Query calls", str(scope.calls)),
            ("Records", scope.operation_text()),
            ("Time", f"{result.seconds:.1f} s"),
        )

    def _bulk_rows(self) -> int | None:
        bulk = self._state.bulk
        if bulk is None or bulk.export is None:
            return None
        return bulk.export.rows if bulk.preview is not None else 0

    def grid_page(self) -> GridPage | None:
        bulk = self._state.bulk
        if bulk is not None and bulk.export is not None:
            if bulk.preview is None:
                return None
            query = GridQuery(offset=self._state.offset, limit=PAGE_SIZE)
            return bulk.preview.page(query)
        result = self._state.result
        if result is None:
            return None
        start = self._state.offset
        rows = result.rows[start : start + PAGE_SIZE]
        return GridPage(
            columns=result.columns,
            row_numbers=tuple(range(start + 1, start + 1 + len(rows))),
            rows=rows,
            total_rows=len(result.rows),
            matched_rows=len(result.rows),
            offset=start,
        )

    def page_line(self) -> str:
        total = self._bulk_rows()
        if total is not None:
            if not total:
                return ""
            start = self._state.offset
            return f"Rows {start + 1:,} to {min(start + PAGE_SIZE, total):,} of {total:,} kept"
        result = self._state.result
        if result is None or not result.rows:
            return "No rows" if result is not None else ""
        start = self._state.offset
        end = min(start + PAGE_SIZE, len(result.rows))
        return f"Rows {start + 1:,} to {end:,} of {len(result.rows):,}"

    def can_page(self) -> tuple[bool, bool]:
        total = self._bulk_rows()
        if total is not None:
            start = self._state.offset
            return start > 0, start + PAGE_SIZE < total
        result = self._state.result
        if result is None:
            return False, False
        start = self._state.offset
        return start > 0, start + PAGE_SIZE < len(result.rows)

    def next_page(self) -> None:
        if self.can_page()[1]:
            self._state.offset += PAGE_SIZE

    def previous_page(self) -> None:
        if self.can_page()[0]:
            self._state.offset = max(0, self._state.offset - PAGE_SIZE)

    def keep_reason(self) -> str | None:
        """Why the result can't be kept or exported, or none when it can."""
        state = self._state
        if state.bulk is not None and state.bulk.export is not None:
            if state.bulk.workspace_id != state.workspace_id:
                return OTHER_WORKSPACE
            return None if state.bulk.export.table is not None else "The job found no rows."
        if state.result is None:
            return "Run a query first."
        if state.workspace_id is None:
            return NO_WORKSPACE
        if state.result.capped:
            cap = state.session.workbench.row_cap if state.session else DEFAULT_ROW_CAP
            return (
                f"The result stopped at the row cap of {cap:,}, so it isn't complete. "
                f"Use {BULK_ACTION} to read every row."
            )
        if not state.result.columns:
            return "The query returned no columns, so there is nothing to keep."
        return None

    def export_note(self) -> str:
        session = self._state.session
        cap = session.workbench.row_cap if session else DEFAULT_ROW_CAP
        return (
            f"Default row cap {cap:,}. The file gets a manifest with the org, API version and "
            "a hash of the query, never its text. Exports are raw restricted data."
        )

    def open_dataset(self) -> Artifact:
        state = self._state
        bulk = state.bulk
        if bulk is not None and bulk.export is not None and bulk.export.table is not None:
            if bulk.workspace_id != state.workspace_id:
                raise DataLoaderError(OTHER_WORKSPACE)
            return bulk.export.table
        reason = self.keep_reason()
        if reason is not None or state.session is None or state.result is None:
            raise DataLoaderError(reason or SIGN_IN_HINT)
        assert state.workspace_id is not None  # noqa: S101 - keep_reason checked it
        return state.session.workbench.open_as_dataset(
            state.workspace_id, state.result, active_client=state.client_id
        )

    def suggested_name(self, fmt: str) -> str:
        result = self._state.result
        stem = "query"
        if result is not None and result.columns:
            stem = f"query-{result.fingerprint[:8]}"
        return f"{stem}.{_FORMATS[fmt].value}"

    def export(self, path: str, fmt: str) -> str:
        """Keep the result as a table and export it; returns the words for the status."""
        state = self._state
        bulk = state.bulk
        if bulk is not None and bulk.export is not None:
            return self._export_bulk(bulk, path, fmt)
        reason = self.keep_reason()
        if reason is not None or state.session is None or state.result is None:
            raise DataLoaderError(reason or SIGN_IN_HINT)
        assert state.workspace_id is not None  # noqa: S101 - keep_reason checked it
        state.session.workbench.export(
            state.workspace_id,
            state.result,
            path,
            _FORMATS[fmt],
            active_client=state.client_id,
            overwrite=True,
        )
        return f"Exported {len(state.result.rows):,} rows as {fmt}, with a manifest beside it."


def _records_short(review: BulkReview) -> str:
    return "deleted and archived included" if review.include_deleted else "live records"


__all__ = [
    "BULK_ACTION",
    "EXPORT_FORMATS",
    "PAGE_SIZE",
    "BulkCard",
    "BulkPort",
    "BulkReview",
    "BulkTablesPort",
    "CheckView",
    "QueryPresenter",
    "QuerySession",
    "RunOutcome",
    "SchemaPort",
    "WorkbenchPort",
    "copy_text",
    "scope_text",
]
