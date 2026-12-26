"""The Validate page presenter (INT-031, VAL-01 to VAL-08, VAL-11, mockup 07, GUI-01).

Qt-free: the page in ``validation_page.py`` draws what this presenter holds. A run checks
one table against a saved mapping version on this computer: offline (from the cached
metadata, lookups left unknown) or signed in (parent keys looked up in the org, read only).
Neither is a Salesforce dry run, and the page says so. Rows can be set aside, and the clean
rows or the issue rows kept as a new table and exported; loading arrives in 0.4.0.

INT-063 adds what the redesigned page draws: each tile's share of the rows, the quality
bar's segments, an issue's state and chip tone, the column holding the offending values and
a one-line verdict.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Final, Protocol

import polars as pl

from dataloaderpp.application.exports import LOAD_READY_SUFFIX, LoadReadyRun
from dataloaderpp.application.validation import KeptTable, TargetChecks, ValidationRun
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.exports import ExportFormat
from dataloaderpp.core.mapping import Mapping, Readiness
from dataloaderpp.core.mapping_versions import MappingVersion
from dataloaderpp.core.models import Artifact
from dataloaderpp.core.preflight import PreflightOptions
from dataloaderpp.core.schema import ObjectDescribe
from dataloaderpp.core.validation_runs import LookupMode
from dataloaderpp.ui.data_view import table_label
from dataloaderpp.ui.mapping_view import TablesPort, TargetPort, TargetSession

NO_WORKSPACE: Final = "Open a workspace to validate one of its tables."
NO_MAPPING: Final = "Save a mapping on the Map page first."
NO_ENVIRONMENT: Final = "Pick a target environment in the left panel."
FOOTER: Final = (
    "These checks run on your computer against cached metadata. They are not a Salesforce "
    "dry run: triggers, flows and validation rules can still reject rows."
)
SHOWN_ROWS: Final = 200
LINEAGE: Final = "__dlpp_row"

#: A short title and one line on what each check means and how to clear it.
CHECK_WORDS: Final[dict[str, tuple[str, str]]] = {
    "required_blank": (
        "Required value blank",
        "The field is required and these rows leave it blank.",
    ),
    "key_blank": ("Key blank", "Every row needs its key value to be matched."),
    "duplicate_key": ("Key repeated", "These rows share a key; remove or merge them."),
    "bad_id": ("Not a Salesforce ID", "The value is not a valid 15 or 18 character ID."),
    "id_wrong_object": ("ID of another object", "The ID belongs to a different object."),
    "too_long": ("Too long", "The value is longer than the field allows. Nothing is cut for you."),
    "not_a_number": ("Not a number", "The value can't be read as a number."),
    "not_a_whole_number": ("Not a whole number", "The field takes whole numbers only."),
    "number_too_large": ("Number too large", "The value has more digits than the field holds."),
    "too_many_decimals": ("Too many decimals", "Salesforce rounds these to the field's scale."),
    "bad_date": ("Not a date", "The value isn't a date in the chosen order."),
    "bad_datetime": ("Not a date-time", "The value can't be read as a date and time."),
    "datetime_without_zone": ("Time without a zone", "Set the source time zone to read these."),
    "datetime_ambiguous": ("Time happens twice", "This local time repeats when clocks go back."),
    "datetime_nonexistent": (
        "Time never happens",
        "This local time is skipped when clocks go forward.",
    ),
    "bad_boolean": ("Not true or false", "The field takes true or false."),
    "bad_email": (
        "Email is not a valid address",
        "Salesforce rejects these on an email field. Add a Check emails step in Prepare to "
        "tidy them, set them aside or clear the address.",
    ),
    "picklist_value_invalid": (
        "Picklist value not active",
        "The value isn't active in the target.",
    ),
    "picklist_value_unlisted": (
        "Picklist value not listed",
        "The value isn't listed for the record type.",
    ),
    "dependent_value_invalid": (
        "Dependent value not allowed",
        "The controlling value doesn't allow it.",
    ),
    "dependent_value_unlisted": (
        "Dependent value not checked",
        "The dependency couldn't be checked.",
    ),
    "record_type_unavailable": (
        "Record type not available",
        "The record type isn't available to you.",
    ),
    "address_code_in_name": (
        "Code sent to a name field",
        "This org uses state and country picklists, so this field takes full names. Map "
        "the column to its Code field instead, like BillingStateCode.",
    ),
    "address_name_unlisted": (
        "State or country not listed",
        "This org uses state and country picklists, and the value isn't one of its names.",
    ),
    "state_code_needs_country": (
        "State code without a country code",
        "A state code needs a country code in the same row. Map a country code column, "
        "like BillingCountryCode, or add one in Prepare.",
    ),
    "lookup_not_found": ("Parent not found", "No parent record has this key in the org."),
    "lookup_ambiguous": ("Parent matches twice", "More than one parent has this key."),
    "lookup_bad_id": ("Parent ID not valid", "The parent ID is not a valid ID."),
    "lookup_wrong_object": ("Parent of another object", "The ID points at the wrong object."),
    "lookup_key_invalid": ("Parent key can't be searched", "Pick another parent key field."),
    "lookup_not_a_reference": (
        "Not a lookup field",
        "The mapping looks up a field that isn't a lookup.",
    ),
    "lookup_object_not_allowed": (
        "Parent object not allowed",
        "The field can't point at that object.",
    ),
    "lookup_unchecked": ("Parent not checked", "Sign in and re-run to look the parents up."),
    "xref_ambiguous": ("Translation matches twice", "More than one target matches this value."),
    "xref_default_owner": (
        "Default owner used",
        "No owner matched, so the plan's default owner fills it.",
    ),
    "xref_excluded": ("Translation left out", "The translation table leaves this value out."),
    "xref_inactive": ("Target inactive", "The translated user or queue is inactive."),
    "xref_missing": ("No translation", "No user or table entry matches this value."),
    "xref_not_in_table": ("Not in the translation table", "Add this value to the table."),
    "xref_unchecked": (
        "Translation not checked",
        "For owners, use Check owners on Map; otherwise sign in and re-run.",
    ),
    "xref_wrong_type": (
        "Needs a translation table",
        "This field needs a user or queue translation table.",
    ),
}
_TONES: Final = {
    Readiness.PASS_LOCAL: "positive",
    Readiness.WARNING: "attention",
    Readiness.BLOCKED: "negative",
    Readiness.UNKNOWN: "neutral",
}
_STATE_WORDS: Final = {
    Readiness.BLOCKED: "blocked",
    Readiness.WARNING: "with a warning",
    Readiness.UNKNOWN: "not checked",
    Readiness.PASS_LOCAL: "ready",
}
_ORDER: Final = {Readiness.BLOCKED: 0, Readiness.WARNING: 1, Readiness.UNKNOWN: 2}
#: The presenter's tones as the skin's chip tones (INT-063).
TONE_CHIPS: Final = {
    "positive": "success",
    "attention": "warning",
    "negative": "danger",
    "neutral": "neutral",
}
#: An issue's state in a word, for the navigator (INT-063).
_STATE_TITLES: Final = {
    Readiness.BLOCKED: "Blocked",
    Readiness.WARNING: "Warning",
    Readiness.UNKNOWN: "Not checked",
    Readiness.PASS_LOCAL: "Ready",
}


def share_words(count: int, total: int) -> str:
    """``count`` as a share of ``total`` rows in words (INT-063). Never says 0% or 100%
    unless it is exactly so: a single blocked row in 5,000 reads "<0.1%"."""
    if total <= 0:
        return ""
    if count <= 0:
        return "0% of rows"
    if count >= total:
        return "100% of rows"
    share = count * 100 / total
    if share < 0.1:
        return "<0.1% of rows"
    if share > 99.9:
        return ">99.9% of rows"
    return f"{share:.1f}% of rows"


def verdict(rows: int, ready: int, warning: int, blocked: int, unknown: int) -> tuple[str, str]:
    """The run in one line and its chip tone, by the worst state any row has (INT-063)."""
    if rows <= 0:
        return "No rows to check", "neutral"
    if blocked:
        return f"{blocked:,} of {rows:,} rows blocked", "danger"
    if warning:
        return f"{warning:,} of {rows:,} rows with a warning", "warning"
    if unknown:
        return f"{unknown:,} of {rows:,} rows not checked", "neutral"
    if ready >= rows:
        return f"All {rows:,} rows ready locally", "success"
    return f"{ready:,} of {rows:,} rows ready locally", "success"


class ValidationPort(Protocol):
    def run(
        self,
        workspace_id: str,
        artifact_id: str,
        mapping_id: str,
        describe: ObjectDescribe,
        *,
        active_client: str | None,
        version: int | None = None,
        target: TargetChecks | None = None,
        options: PreflightOptions | None = None,
    ) -> ValidationRun: ...
    def exclude(self, run: ValidationRun, lineage: Iterable[int]) -> ValidationRun: ...
    def include(self, run: ValidationRun, lineage: Iterable[int]) -> ValidationRun: ...
    def issue_rows(
        self,
        run: ValidationRun,
        code: str,
        field_name: str,
        *,
        active_client: str | None,
        limit: int = 200,
    ) -> pl.DataFrame: ...
    def keep_clean(self, run: ValidationRun, *, active_client: str | None) -> KeptTable: ...
    def keep_issues(self, run: ValidationRun, *, active_client: str | None) -> KeptTable: ...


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


class ExportPort(Protocol):
    def export(
        self,
        workspace_id: str,
        artifact_id: str,
        path: str,
        fmt: ExportFormat,
        *,
        active_client: str | None,
        overwrite: bool = False,
    ) -> object: ...


class LoadReadyPort(Protocol):
    def ready_rows(self, run: ValidationRun) -> int: ...
    def write(
        self,
        run: ValidationRun,
        describe: ObjectDescribe,
        path: str,
        *,
        active_client: str | None,
        overwrite: bool = False,
    ) -> LoadReadyRun: ...


#: Board 46 (INT-149): why the load-ready download is off.
LOAD_READY_NOT_VALIDATED: Final = (
    "Download is off until Validate has run on this table and mapping."
)
LOAD_READY_ALL_BLOCKED: Final = "Every row has a blocking error, so there is nothing ready to load."


@dataclass(frozen=True, slots=True)
class Tile:
    label: str
    count: int
    tone: str
    #: The share of the checked rows in words (INT-063).
    share: str = ""

    @property
    def chip(self) -> str:
        """The skin's chip tone for this tile."""
        return TONE_CHIPS.get(self.tone, "neutral")


@dataclass(frozen=True, slots=True)
class IssueLine:
    """One check on one field, with its rows."""

    code: str
    field: str
    readiness: Readiness
    rows: int

    @property
    def title(self) -> str:
        return CHECK_WORDS.get(self.code, (self.code.replace("_", " ").capitalize(), ""))[0]

    @property
    def label(self) -> str:
        return f"{self.title} · {self.field}"

    @property
    def state(self) -> str:
        """Blocked, Warning or Not checked (INT-063)."""
        return _STATE_TITLES[self.readiness]

    @property
    def tone(self) -> str:
        """The skin's chip tone for the issue's state (INT-063)."""
        return TONE_CHIPS[_TONES[self.readiness]]

    @property
    def count(self) -> str:
        return f"{self.rows:,} row{'s' if self.rows != 1 else ''}"


@dataclass(frozen=True, slots=True)
class IssueDetail:
    heading: str
    explanation: str
    headers: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    shown: str
    #: The columns (by index in ``headers``) holding the offending values (INT-063).
    flagged: tuple[int, ...] = ()
    #: The chip tone the offending cells are washed in.
    tone: str = "danger"


@dataclass(frozen=True, slots=True)
class HandOff:
    """What Validate hands the Load step (INT-088): the clean rows kept as a new table, the
    mapping version the checks ran against, and how many rows the table left out."""

    table: Artifact
    mapping: Mapping
    version: int
    excluded: int


@dataclass(slots=True)
class _State:
    workspace_id: str | None = None
    client_id: str | None = None
    environment_id: str | None = None
    label: str = ""
    table_id: str | None = None
    table_name: str = ""
    mapping_id: str | None = None
    run: ValidationRun | None = None
    #: The target object's fields the last run used, for the load-ready CSV (INT-149).
    describe: ObjectDescribe | None = None
    issue: IssueLine | None = None
    tables: dict[str, str] = field(default_factory=dict)


class ValidationPresenter:
    """The Validate page's words and rules over the validation service."""

    def __init__(
        self,
        validation: ValidationPort,
        mappings: SavedMappingsPort,
        tables: TablesPort,
        target: TargetPort,
        exports: ExportPort,
        load_ready: LoadReadyPort | None = None,
    ) -> None:
        self._validation = validation
        self._mappings = mappings
        self._tables = tables
        self._target = target
        self._exports = exports
        self._load_ready = load_ready
        self._state = _State()

    # -- choices --------------------------------------------------------------------------

    def set_workspace(self, workspace_id: str | None, client_id: str | None) -> None:
        state = self._state
        if workspace_id != state.workspace_id:
            state.table_id, state.mapping_id, state.run, state.issue = None, None, None, None
        state.workspace_id, state.client_id = workspace_id, client_id

    def set_environment(self, environment_id: str | None, label: str) -> None:
        state = self._state
        if environment_id != state.environment_id:
            state.run, state.issue = None, None
        state.environment_id, state.label = environment_id, label

    @property
    def workspace_id(self) -> str | None:
        return self._state.workspace_id

    @property
    def environment_id(self) -> str | None:
        return self._state.environment_id

    @property
    def table_id(self) -> str | None:
        return self._state.table_id

    @property
    def mapping_id(self) -> str | None:
        return self._state.mapping_id

    def tables(self) -> list[tuple[str, str]]:
        state = self._state
        if state.workspace_id is None:
            return []
        try:
            found = self._tables.tables(state.workspace_id, active_client=state.client_id)
        except DataLoaderError:
            return []
        state.tables = {t.artifact_id: table_label(t) for t in found}
        return list(state.tables.items())

    def mappings(self) -> list[tuple[str, str]]:
        state = self._state
        if state.workspace_id is None:
            return []
        try:
            saved = self._mappings.mappings(state.workspace_id, active_client=state.client_id)
        except DataLoaderError:
            return []
        return [(v.mapping_id, f"{v.mapping_id} · v{v.version}") for v in saved]

    def choose(self, table_id: str | None, mapping_id: str | None) -> None:
        state = self._state
        if (table_id, mapping_id) != (state.table_id, state.mapping_id):
            state.run, state.issue = None, None
        state.table_id, state.mapping_id = table_id, mapping_id
        state.table_name = state.tables.get(table_id or "", table_id or "")

    def newest_version(self) -> int | None:
        """The newest saved version of the chosen mapping (INT-097); None when unknown."""
        state = self._state
        if state.workspace_id is None or state.mapping_id is None:
            return None
        try:
            saved = self._mappings.mappings(state.workspace_id, active_client=state.client_id)
        except DataLoaderError:
            return None
        return next((v.version for v in saved if v.mapping_id == state.mapping_id), None)

    def stale(self) -> str | None:
        """Why the last run no longer counts: Map saved a newer mapping version after it
        (INT-097). None when there is no run or it used the newest version."""
        run = self._state.run
        if run is None:
            return None
        newest = self.newest_version()
        if newest is None or newest <= run.summary.mapping_version:
            return None
        return f"Mapping v{newest} was saved after these checks. Run the checks again."

    def issues_empty(self) -> tuple[str, str]:
        """The issue list's words when it has no line (INT-097)."""
        run = self._state.run
        if run is None:
            return ("No issues yet", "Run the checks first.")
        s = run.summary
        passed = max(s.rows - s.rows_excluded, 0)
        words = f"All {passed:,} row{'s' if passed != 1 else ''} passed the checks."
        if s.rows_excluded:
            aside = s.rows_excluded
            words += f" {aside:,} row{'s are' if aside != 1 else ' is'} set aside."
        return ("No issues found", words)

    def can_run(self) -> str | None:
        state = self._state
        if state.workspace_id is None:
            return NO_WORKSPACE
        if state.table_id is None:
            return "Pick a table to check."
        if state.mapping_id is None:
            return NO_MAPPING
        if state.environment_id is None:
            return NO_ENVIRONMENT
        return None

    # -- running --------------------------------------------------------------------------

    def run(self, *, sign_in: bool = False) -> str:
        """Run the checks; blocking, so the page calls it off the window's thread."""
        reason = self.can_run()
        if reason is not None:
            raise DataLoaderError(reason)
        state = self._state
        workspace_id, table_id = state.workspace_id or "", state.table_id or ""
        mapping_id, environment_id = state.mapping_id or "", state.environment_id or ""
        session = self._target(environment_id, sign_in)
        if session is None:
            raise DataLoaderError(
                f"{state.label} isn't bound to an org yet. Sign in once to cache its fields."
            )
        _record, mapping = self._mappings.load(
            workspace_id, mapping_id, active_client=state.client_id
        )
        describe = session.schema.describe(mapping.object)
        target = None
        if session.finder is not None:
            target = TargetChecks(
                finder=session.finder,
                parents=_parents(session, mapping),
                org_id=session.org_id or None,
            )
        state.run = self._validation.run(
            workspace_id,
            table_id,
            mapping_id,
            describe,
            active_client=state.client_id,
            target=target,
        )
        state.describe = describe
        state.issue = None
        summary = state.run.summary
        return f"Checked {summary.rows:,} rows: {summary.rows_blocked:,} blocked."

    @property
    def run_result(self) -> ValidationRun | None:
        return self._state.run

    # -- the result -----------------------------------------------------------------------

    def title(self) -> str:
        state = self._state
        run = state.run
        if run is None:
            return f"Validate · {state.table_name}" if state.table_name else "Validate"
        s = run.summary
        return (
            f"Validate · {state.table_name} · mapping v{s.mapping_version} → "
            f"{s.object_name} {s.operation.value} on {state.label}"
        )

    def checked(self) -> str:
        run = self._state.run
        if run is None:
            return ""
        s = run.summary
        when = s.checked_at.astimezone().strftime("%H:%M")
        mode = (
            "lookups checked in the org"
            if s.lookups is LookupMode.CHECKED
            else ("offline, lookups not checked")
        )
        return f"Checked {when}, {s.rows:,} rows, {mode}"

    def tiles(self) -> tuple[Tile, ...]:
        run = self._state.run
        if run is None:
            return ()
        s = run.summary
        return tuple(
            Tile(label, count, _TONES[readiness], share_words(count, s.rows))
            for label, count, readiness in (
                ("Ready locally", s.rows_ready, Readiness.PASS_LOCAL),
                ("Warning", s.rows_warning, Readiness.WARNING),
                ("Blocked", s.rows_blocked, Readiness.BLOCKED),
                ("Unknown", s.rows_unknown, Readiness.UNKNOWN),
            )
        )

    def distribution(self) -> tuple[tuple[str, float], ...]:
        """The quality bar (INT-063): each state's chip tone and its share of the rows, in
        the order ready, warning, blocked, unknown; empty before a run."""
        run = self._state.run
        if run is None or run.summary.rows <= 0:
            return ()
        rows = run.summary.rows
        return tuple((tile.chip, tile.count / rows) for tile in self.tiles())

    def verdict(self) -> tuple[str, str]:
        """The run in one line and its chip tone; empty before a run (INT-063)."""
        run = self._state.run
        if run is None:
            return "", "neutral"
        s = run.summary
        return verdict(s.rows, s.rows_ready, s.rows_warning, s.rows_blocked, s.rows_unknown)

    def excluded_note(self) -> str:
        run = self._state.run
        if run is None or not run.summary.rows_excluded:
            return ""
        n = run.summary.rows_excluded
        return f"{n:,} row{'s' if n != 1 else ''} set aside; they stay out of the clean rows."

    def issues(self) -> tuple[IssueLine, ...]:
        run = self._state.run
        if run is None:
            return ()
        lines = [
            IssueLine(c.code, c.field, c.readiness, c.rows)
            for c in run.summary.counts
            if c.readiness is not Readiness.PASS_LOCAL
        ]
        lines.sort(key=lambda line: (_ORDER.get(line.readiness, 3), -line.rows, line.label))
        return tuple(lines)

    def select_issue(self, index: int) -> IssueDetail | None:
        found = self.issues()
        if not 0 <= index < len(found):
            self._state.issue = None
            return None
        self._state.issue = found[index]
        return self.detail()

    def selected_index(self) -> int:
        """Where the selected issue sits in ``issues()``, or -1."""
        chosen = self._state.issue
        if chosen is None:
            return -1
        for index, line in enumerate(self.issues()):
            if (line.code, line.field) == (chosen.code, chosen.field):
                return index
        return -1

    def detail(self) -> IssueDetail | None:
        state = self._state
        issue, run = state.issue, state.run
        if issue is None or run is None:
            return None
        frame = self._validation.issue_rows(
            run, issue.code, issue.field, active_client=state.client_id, limit=SHOWN_ROWS
        )
        columns = [c for c in frame.columns if c != LINEAGE]
        headers = ["Row", *columns]
        long_text = issue.code == "too_long" and columns
        if long_text:
            headers.append("Length")
        rows = []
        for record in frame.iter_rows(named=True):
            cells = [f"{record[LINEAGE]:,}"] + [_cell(record[c]) for c in columns]
            if long_text:
                cells.append(f"{len(str(record[columns[-1]] or '')):,}")
            rows.append(tuple(cells))
        heading = f"{issue.title} · {issue.rows:,} rows {_STATE_WORDS[issue.readiness]}"
        explanation = CHECK_WORDS.get(issue.code, ("", ""))[1]
        shown = f"Showing {len(rows):,} of {issue.rows:,}"
        found = self.issue_source()
        flagged = (headers.index(found[1]),) if found is not None and found[1] in columns else ()
        return IssueDetail(
            heading,
            f"{issue.field}: {explanation}",
            tuple(headers),
            tuple(rows),
            shown,
            flagged,
            issue.tone,
        )

    def issue_source(self) -> tuple[str, str] | None:
        """(table ID, source column) behind the selected issue, for Fix in Prepare."""
        state = self._state
        issue, run = state.issue, state.run
        if issue is None or run is None:
            return None
        entry = next((f for f in run.mapping.fields if f.target == issue.field), None)
        if entry is None or entry.source is None:
            return None
        return run.table.id, entry.source

    # -- acting on rows -------------------------------------------------------------------

    def exclude_issue(self) -> str:
        """Set aside every row of the selected issue."""
        state = self._state
        if state.run is None or state.issue is None:
            raise DataLoaderError("Pick an issue first.")
        rows = state.run.rows_with(state.issue.code, state.issue.field)
        before = state.run.summary.rows_excluded
        state.run = self._validation.exclude(state.run, rows)
        added = state.run.summary.rows_excluded - before
        return f"{added:,} row{'s' if added != 1 else ''} set aside."

    def include_all(self) -> str:
        state = self._state
        if state.run is None or not state.run.excluded:
            return "No rows are set aside."
        count = len(state.run.excluded)
        state.run = self._validation.include(state.run, state.run.excluded)
        return f"{count:,} row{'s' if count != 1 else ''} back in."

    def can_export(self) -> str | None:
        if self._state.run is None:
            return "Run the checks first."
        return None

    def export(self, which: str, path: str, fmt: str) -> str:
        """Keep the clean rows (``which`` = "clean") or the issue rows as a new table, then
        export it."""
        state = self._state
        run = state.run
        if run is None or state.workspace_id is None:
            raise DataLoaderError("Run the checks first.")
        if which == "clean":
            kept = self._validation.keep_clean(run, active_client=state.client_id)
        else:
            kept = self._validation.keep_issues(run, active_client=state.client_id)
        self._exports.export(
            state.workspace_id,
            kept.table.id,
            path,
            ExportFormat(fmt),
            active_client=state.client_id,
            overwrite=True,
        )
        rows = kept.manifest.rows
        what = "clean rows" if which == "clean" else "issue rows"
        return f"Kept {rows:,} {what} as a new table and exported them."

    # -- load-ready CSV (INT-149) -------------------------------------------------------

    def can_download(self) -> str | None:
        """Why the load-ready CSV can't be downloaded now; None when it can."""
        state = self._state
        run = state.run
        if self._load_ready is None or run is None or state.describe is None:
            return LOAD_READY_NOT_VALIDATED
        stale = self.stale()
        if stale is not None:
            return stale
        if self._load_ready.ready_rows(run) == 0:
            return LOAD_READY_ALL_BLOCKED
        return None

    def load_ready_note(self) -> str:
        """The line beside the download: ready rows, the format, and what is left out."""
        state = self._state
        run = state.run
        reason = self.can_download()
        if reason is not None or run is None or self._load_ready is None:
            return reason or LOAD_READY_NOT_VALIDATED
        ready = self._load_ready.ready_rows(run)
        out = run.summary.rows - ready
        note = f"{ready:,} ready row{'s' if ready != 1 else ''}, UTF-8, comma."
        if out:
            note += (
                f" The {out:,} row{'s' if out != 1 else ''} that can't load "
                f"{'are' if out != 1 else 'is'} left out and listed in the manifest beside it."
            )
        return note

    def load_ready_name(self) -> str:
        """The file name the save dialog offers: the table's name, then .load-ready.csv."""
        stem = self._state.table_name or "table"
        safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in stem).strip("._")
        return f"{safe or 'table'}{LOAD_READY_SUFFIX}"

    def download(self, path: str) -> str:
        """Write the load-ready CSV and its manifest; the save dialog already asked about a
        file of that name, so it is replaced."""
        reason = self.can_download()
        state = self._state
        run, describe = state.run, state.describe
        if reason is not None or self._load_ready is None or run is None or describe is None:
            raise DataLoaderError(reason or LOAD_READY_NOT_VALIDATED)
        done = self._load_ready.write(
            run, describe, path, active_client=state.client_id, overwrite=True
        )
        rows = done.manifest.rows
        left = done.manifest.rows_left_out
        words = f"Wrote {rows:,} row{'s' if rows != 1 else ''} to {done.path.name}."
        if left:
            words += (
                f" Left out {left:,} row{'s' if left != 1 else ''} that can't load, listed in "
                f"{done.manifest_path.name}."
            )
        return words

    def hand_off(self) -> HandOff:
        """Keep the clean rows as a new table for the Load step, with the mapping version the
        checks ran against. Only once the checks ran and no row is blocked."""
        state = self._state
        run = state.run
        if run is None or state.workspace_id is None:
            raise DataLoaderError("Run the checks first.")
        stale = self.stale()
        if stale is not None:
            raise DataLoaderError(stale)
        blocked = run.summary.rows_blocked
        if blocked:
            raise DataLoaderError(
                f"{blocked:,} row{'s are' if blocked != 1 else ' is'} blocked. "
                "Fix them in Prepare or set them aside first."
            )
        summary = run.summary
        _record, mapping = self._mappings.load(
            state.workspace_id,
            summary.mapping_id,
            summary.mapping_version,
            active_client=state.client_id,
        )
        kept = self._validation.keep_clean(run, active_client=state.client_id)
        return HandOff(kept.table, mapping, summary.mapping_version, kept.manifest.rows_left_out)

    def banner(self) -> str:
        state = self._state
        if state.workspace_id is None:
            return NO_WORKSPACE
        reason = self.can_run()
        if reason is not None:
            return reason
        if state.run is None:
            return "Run the checks to see which rows are ready."
        return self.stale() or ""


def _parents(session: TargetSession, mapping: Mapping) -> dict[str, ObjectDescribe]:
    """Describes of the parent objects the mapping looks keys up in, from the cache."""
    parents: dict[str, ObjectDescribe] = {}
    for entry in mapping.fields:
        if entry.lookup is None or entry.lookup.object in parents:
            continue
        try:
            parents[entry.lookup.object] = session.schema.describe(entry.lookup.object)
        except DataLoaderError:
            continue
    return parents


def _cell(value: object) -> str:
    if value is None:
        return ""
    text = str(value)
    return text if len(text) <= 80 else text[:77] + "…"


__all__ = [
    "CHECK_WORDS",
    "FOOTER",
    "TONE_CHIPS",
    "ExportPort",
    "IssueDetail",
    "IssueLine",
    "SavedMappingsPort",
    "Tile",
    "ValidationPort",
    "ValidationPresenter",
    "share_words",
    "verdict",
]
