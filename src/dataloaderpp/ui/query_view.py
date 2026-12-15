"""The Query page presenter (INT-025, §9.2, mockup 05, GUI-01, GUI-05).

Qt-free: every word the SOQL workbench shows, and every rule behind a click, lives here.
The page in ``query_page.py`` only draws what this presenter holds and runs ``run`` on a
worker thread.

The presenter opens one session per environment, through the ``connect`` port the
composition root gives it (a saved ``dlpp login`` sign-in in the MVP window). Production is
said in words. Query text stays in this presenter's memory only: history is never written
to disk, and nothing here logs a literal.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Final, Protocol

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.exports import ExportFormat
from dataloaderpp.core.models import Artifact
from dataloaderpp.core.preview import GridPage
from dataloaderpp.core.schema import GlobalDescribe, ObjectDescribe
from dataloaderpp.core.soql import (
    DEFAULT_ROW_CAP,
    QueryResult,
    QueryScope,
    SoqlCancelledError,
    parse_select,
)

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


@dataclass(frozen=True, slots=True)
class QuerySession:
    """One environment's read-only workbench, its schema and the org it reads."""

    workbench: WorkbenchPort
    schema: SchemaPort
    org_id: str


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


def scope_text(scope: QueryScope) -> str:
    calls = scope.calls
    return (
        f"Scope check: {scope.rows_text()}, {calls} query call{'s' if calls != 1 else ''}, "
        f"{scope.operation_text()}"
    )


class QueryPresenter:
    """The SOQL workbench's words and rules, over a ``connect`` port per environment."""

    def __init__(self, connect: Callable[[str], QuerySession]) -> None:
        self._connect = connect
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
        state.scope = None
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
        self._state.scope = outcome.scope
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

    # -- results ------------------------------------------------------------------------

    @property
    def result(self) -> QueryResult | None:
        return self._state.result

    def results_title(self) -> str:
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

    def grid_page(self) -> GridPage | None:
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
        result = self._state.result
        if result is None or not result.rows:
            return "No rows" if result is not None else ""
        start = self._state.offset
        end = min(start + PAGE_SIZE, len(result.rows))
        return f"Rows {start + 1:,} to {end:,} of {len(result.rows):,}"

    def can_page(self) -> tuple[bool, bool]:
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
        if state.result is None:
            return "Run a query first."
        if state.workspace_id is None:
            return NO_WORKSPACE
        if state.result.capped:
            cap = state.session.workbench.row_cap if state.session else DEFAULT_ROW_CAP
            return (
                f"The result stopped at the row cap of {cap:,}, so it isn't complete. "
                "Run larger reads as a Bulk query job."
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


__all__ = [
    "EXPORT_FORMATS",
    "PAGE_SIZE",
    "CheckView",
    "QueryPresenter",
    "QuerySession",
    "RunOutcome",
    "SchemaPort",
    "WorkbenchPort",
    "copy_text",
    "scope_text",
]
