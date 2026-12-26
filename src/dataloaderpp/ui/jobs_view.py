"""The Jobs page presenter (INT-042, §11.3, ENV-06, ENV-08, GUI-04, mockup 08).

Qt-free: the page in ``jobs_page.py`` draws what this presenter holds. It lists a
workspace's jobs and shows one job's own plan target, which the left panel's selection never
changes; its counts, which add up to the planned rows; its errors grouped by field and code
with what each code usually means; and three actions. Cancel asks through the journal and
the run aborts the Salesforce job at its next check; Create retry table makes a new table,
never a plan or a job; Reveal shows failed rows' values on this computer after a confirm.

When a workspace opens, jobs left Submitting by a closed app become Unknown (interrupted),
once per workspace per window, and are never sent again. Nothing here talks to Salesforce.

INT-064 turns the page into an operations console. Each row carries an icon (a Lucide shape
already in the app), a chip tone, its state and API in words and the text a search
matches. The detail leads with the outcome and its counts, and carries the quality bar's
segments, the stages the job reached with their times, the journal as timeline lines, the
stored result files and the reconciled rows: row, outcome, Salesforce ID and error codes,
never a field value.

INT-119: a load too big for one Bulk job runs as parts, one Bulk job each. The list shows
the plan's job with its part count, never the parts as jobs of their own; the detail lists
each part with its state, counts and Salesforce job, and the reconciled rows join every
part's result files.

INT-124: a card on the overview says what Salesforce said about how each part ran: retries,
total, API and automation processing time and how it ran, "blank" for a number Salesforce
didn't give (never 0), and the Advisor hints named by part. Salesforce's message can quote
a record value, so the detail only says that one exists; the page reads it from its
restricted file when the person asks, and nothing here logs it.

INT-130: Save successes… and Save failures… write an ended job's rows to a CSV or Excel
file the person picks.

INT-133: the "Where rows went" tab traces the table the job loaded, stage by stage, through
the drop-off service, reusing the reconciliation the page already read. Each button says how many rows its file holds, or why it is off: the
job hasn't finished, Salesforce's results aren't on this computer, the workspace is
archived, or there are no such rows. Excel is offered only up to an Excel sheet's rows. The
file holds record values and goes only where the person saves it; the presenter keeps its
path for Show in folder and nothing else.
"""

from __future__ import annotations

import builtins
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final, Protocol

from dataloaderpp.application.jobs import RecoveryItem, RetryTable, RevealedRows
from dataloaderpp.application.plans import PlanView
from dataloaderpp.core.advisor import job_hints
from dataloaderpp.core.bulk_ingest import IngestTarget, IngestUpload
from dataloaderpp.core.drop_off import DropOffTrace
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.journal import (
    JobApi,
    JobDiagnosis,
    JobEvent,
    JobReason,
    JobRecord,
    JobRunningError,
    RecoveryAction,
    ResultKind,
    marked_not_sent,
)
from dataloaderpp.core.models import ApprovalMethod, JobState
from dataloaderpp.core.reconcile import (
    ErrorGroup,
    Reconciliation,
    RowOutcome,
    RowResult,
    group_errors,
)
from dataloaderpp.core.registry import Client, Environment, ExpectedType, OrgFamily
from dataloaderpp.core.result_export import (
    EXCEL_ROW_LIMIT,
    ResultExportError,
    ResultFileKind,
    ResultFormat,
    SavedResults,
    result_counts,
)
from dataloaderpp.ui.drop_off_view import NO_TRACE, DropOffView, drop_off_view

S = JobState

NO_WORKSPACE: Final = "Open a workspace to see its jobs."
TRACE_OFF: Final = "Where rows went isn't available in this window."
NO_JOBS: Final = "No jobs in this workspace yet. A job appears here when an approved plan runs."
CLOSING_NOTE: Final = (
    "Closing DataLoader++ doesn't stop jobs already sent to Salesforce. Reopen to see their "
    "outcome."
)
VALUES_NOTE: Final = "Error rows are logged without field values."
REVEAL_TEXT: Final = "Reveal values for this job (stays on this computer)"
REVEAL_CONFIRM: Final = (
    "Show this job's failed rows with their values? They are read from the workspace on this "
    "computer and never sent anywhere. The log records only that you looked and how many rows."
)
CANCEL_CONFIRM: Final = (
    "Ask Salesforce to stop this job? Rows it has already processed stay processed; the rest "
    "are not sent. The outcome shows here when Salesforce confirms."
)
CANCEL_ASKED: Final = (
    "Cancel asked. DataLoader++ aborts the Salesforce job at its next check; rows already "
    "processed stay processed."
)
RETRY_NOTE: Final = "A retry is a new table that you check, plan and approve again."
BULK_ERRORS: Final = (
    "Errors and retry for a Bulk job need its upload rebuilt from its plan, which this "
    "window can't do."
)
RETENTION_NOTE: Final = (
    "Salesforce keeps a Bulk job's results for 7 days. DataLoader++ already keeps a copy of "
    "them in this workspace."
)
NO_ERRORS: Final = "No failed rows."
SAVE_NOTE: Final = (
    "Both files hold record values. They go only where you save them; the app keeps no copy "
    "and logs only the row count."
)
NO_FAILURES: Final = "Every row went in."
NO_SUCCESSES: Final = "No row went in."
EXCEL_OFF: Final = "Excel holds up to 1,048,575 rows, so this file can be saved as CSV only."
_NOT_ENDED: Final = "You can save the results once the job finishes."
#: INT-131: Review in Advisor, on (its tip) or off (why).
REVIEW_TIP: Final = (
    "Groups this job's failed and unprocessed rows by error code and field in the Load "
    "Advisor, with a suggested fix for each. Nothing is sent."
)
REVIEW_RUNNING: Final = "Off while the job runs."
REVIEW_NOTHING: Final = "Every row went in, so there's nothing to review."
REVIEW_PART: Final = "This is one part of a larger load. Review the load from its first job."
_ONE: Final = {ResultFileKind.SUCCESSES: "success", ResultFileKind.FAILURES: "failure"}
_UNSAFE_NAME: Final = str.maketrans(dict.fromkeys('<>:"/\\|?*', "-"))
LIVE_COUNTS: Final = "The counts fill in when Salesforce finishes the job."
_PATH: Final = " \u203a "
#: INT-127 (boards 33-34): a Bulk job that stopped before uploading, ended with its rows
#: not sent when the workspace reopens.
NOT_SENT_STATE: Final = "Failed, rows not sent"
NOT_SENT_NOTE: Final = (
    "DataLoader++ stopped before uploading any of this job's rows, so none reached "
    "Salesforce. Every row is marked not sent: Create retry table makes them a new table "
    "you check, plan and approve again."
)
#: INT-132 (board 35): a Bulk job left at Salesforce when the app closed.
NOT_WATCHED_STATE: Final = "Running at Salesforce, not watched"
NOT_WATCHED_NOTE: Final = (
    "DataLoader++ was closed while this job ran. It is still running at Salesforce, and "
    "nothing is watching it."
)
KEEP_WATCHING_TIP: Final = (
    "Keep watching asks Salesforce how the job is going and downloads its results when it "
    "ends. It never sends the rows again."
)
WATCHING: Final = "Watching. The results download when Salesforce finishes the job."
WATCH_HELD: Final = "Keep watching is off: another dlpp run is watching this job."


def not_sent_notice(count: int) -> str:
    """The banner when reopening marked jobs that never uploaded as not sent (INT-127)."""
    jobs = "1 job" if count == 1 else f"{count:,} jobs"
    verb = "it" if count == 1 else "them"
    return (
        f"{jobs} stopped before uploading any rows, so none reached Salesforce. The rows are "
        f"marked not sent; Create retry table sends {verb} again after you approve."
    )


def left_notice(count: int) -> str:
    """The banner for Bulk jobs left at Salesforce when the app closed (INT-132)."""
    jobs = "1 job was" if count == 1 else f"{count:,} jobs were"
    return f"{jobs} left at Salesforce when DataLoader++ closed. Nothing was sent again."


SHORT_HASH: Final = 12

#: What a common Salesforce error code usually means, in plain words.
CODE_MEANINGS: Final[dict[str, str]] = {
    "REQUIRED_FIELD_MISSING": "A required field is blank in these rows.",
    "INVALID_OR_NULL_FOR_RESTRICTED_PICKLIST": "The value isn't allowed in a restricted picklist.",
    "UNABLE_TO_LOCK_ROW": "Record busy; usually safe to retry.",
    "DUPLICATE_VALUE": "Another record already has this unique value.",
    "DUPLICATES_DETECTED": "A duplicate rule in the org blocked these rows.",
    "FIELD_CUSTOM_VALIDATION_EXCEPTION": "A validation rule in the org rejected these rows.",
    "FIELD_INTEGRITY_EXCEPTION": "A value doesn't fit the field, often a bad lookup ID.",
    "INVALID_CROSS_REFERENCE_KEY": "A lookup points at a record that doesn't exist or isn't "
    "visible to you.",
    "INVALID_FIELD": "The field doesn't exist on the object or isn't visible to you.",
    "INVALID_FIELD_FOR_INSERT_UPDATE": "The field can't be set on insert or update.",
    "INSUFFICIENT_ACCESS_ON_CROSS_REFERENCE_ENTITY": "You lack access to a related record.",
    "INSUFFICIENT_ACCESS_OR_READONLY": "You lack access to the record or the field.",
    "STRING_TOO_LONG": "The value is longer than the field allows.",
    "INVALID_EMAIL_ADDRESS": "The value isn't a valid email address.",
    "MALFORMED_ID": "The value isn't a valid Salesforce ID.",
    "ENTITY_IS_DELETED": "The record was deleted.",
    "CANNOT_INSERT_UPDATE_ACTIVATE_ENTITY": "A trigger or flow in the org failed on these rows.",
    "ALL_OR_NONE_OPERATION_ROLLED_BACK": "Rolled back because another row in its batch failed; "
    "safe to retry.",
    "REQUEST_RUNNING_TOO_LONG": "Salesforce stopped the request; usually safe to retry.",
}
UNLISTED_MEANING: Final = "Read the message for these rows in the job's failure file."

_SYMBOLS: Final = {
    S.APPROVED: "○",
    S.SUBMITTING: "↻",
    S.RUNNING: "↻",
    S.CANCEL_REQUESTED: "■",
    S.UNKNOWN: "?",
    S.COLLECTING: "↓",
    S.SUCCEEDED: "✓",
    S.PARTIAL: "⚠",
    S.FAILED: "✕",
}
_WORDS: Final = {
    S.APPROVED: "Approved, not sent",
    S.SUBMITTING: "Sending",
    S.RUNNING: "Running",
    S.CANCEL_REQUESTED: "Cancel requested",
    S.UNKNOWN: "Unknown",
    S.COLLECTING: "Collecting results",
    S.SUCCEEDED: "Succeeded",
    S.PARTIAL: "Partial",
    S.FAILED: "Failed",
}
_UNKNOWN_WHY: Final = {
    JobReason.INTERRUPTED: "app closed mid-job",
    JobReason.RESPONSE_LOST: "no answer from Salesforce",
    JobReason.SUBMIT_REFUSED: "refused before Salesforce took it",
    JobReason.CANCEL_UNCERTAIN: "cancel not confirmed",
}
_TONES: Final = {
    S.SUCCEEDED: "positive",
    S.PARTIAL: "attention",
    S.FAILED: "negative",
    S.UNKNOWN: "attention",
    S.CANCEL_REQUESTED: "attention",
}
LIVE: Final = frozenset({S.SUBMITTING, S.RUNNING, S.CANCEL_REQUESTED, S.COLLECTING})
_ENDED: Final = frozenset({S.SUCCEEDED, S.PARTIAL, S.FAILED, S.UNKNOWN})
_API_WORDS: Final = {
    JobApi.REST_COLLECTIONS: "REST Collections · not all-or-nothing",
    JobApi.BULK_INGEST: "Bulk API 2.0 · not all-or-nothing",
}


#: Each state's icon (INT-064), from the Lucide shapes the app already ships.
STATE_ICONS: Final[dict[JobState, str]] = {
    S.APPROVED: "circle-dashed",
    S.SUBMITTING: "refresh-cw",
    S.RUNNING: "refresh-cw",
    S.CANCEL_REQUESTED: "x",
    S.UNKNOWN: "circle-help",
    S.COLLECTING: "download",
    S.SUCCEEDED: "circle-check",
    S.PARTIAL: "triangle-alert",
    S.FAILED: "x",
}
#: Each state's chip tone (INT-064): live jobs in the accent, an ended job by its outcome.
_CHIPS: Final[dict[JobState, str]] = {
    S.SUBMITTING: "info",
    S.RUNNING: "info",
    S.COLLECTING: "info",
    S.CANCEL_REQUESTED: "warning",
    S.UNKNOWN: "warning",
    S.SUCCEEDED: "success",
    S.PARTIAL: "warning",
    S.FAILED: "danger",
}
_API_SHORT: Final = {JobApi.REST_COLLECTIONS: "REST", JobApi.BULK_INGEST: "Bulk"}
#: The stages a job goes through and the states that reach each one (INT-064).
_STAGES: Final[tuple[tuple[str, frozenset[JobState]], ...]] = (
    ("Approved", frozenset({S.APPROVED})),
    ("Sending", frozenset({S.SUBMITTING})),
    ("Running", frozenset({S.RUNNING, S.CANCEL_REQUESTED})),
    ("Collecting results", frozenset({S.COLLECTING})),
)
_OUTCOME_STAGE: Final = "Outcome"
_REASON_WORDS: Final[dict[JobReason, str]] = {
    JobReason.APPROVED: "The plan was approved.",
    JobReason.SUBMIT_STARTED: "DataLoader++ started sending the rows.",
    JobReason.REMOTE_HANDLE_SAVED: "Salesforce took the job; its ID was saved.",
    JobReason.RESPONSE_LOST: "Salesforce gave no answer; nothing is sent again.",
    JobReason.SUBMIT_REFUSED: "Salesforce refused the job before taking it.",
    JobReason.INTERRUPTED: "The app closed while sending; nothing is sent again.",
    JobReason.CANCEL_REQUESTED: "You asked Salesforce to stop the job.",
    JobReason.CANCEL_UNCERTAIN: "Salesforce didn't confirm the cancel.",
    JobReason.REMOTE_FINISHED: "Salesforce finished; results are being collected.",
    JobReason.RECONCILE_STARTED: "Matching the results to the plan's rows.",
    JobReason.COUNTS_RECORDED: "The outcome of every row was recorded.",
}
_RESULT_WORDS: Final = {
    ResultKind.SUCCESS: "Success results",
    ResultKind.FAILURE: "Failure results",
    ResultKind.UNPROCESSED: "Unprocessed rows",
}
#: A reconciled row's outcome in words and its chip tone (INT-064).
RECORD_OUTCOMES: Final[dict[RowOutcome, tuple[str, str]]] = {
    RowOutcome.COMMITTED: ("Committed", "success"),
    RowOutcome.FAILED: ("Failed", "danger"),
    RowOutcome.ROLLED_BACK: ("Rolled back", "danger"),
    RowOutcome.UNPROCESSED: ("Not sent", "warning"),
    RowOutcome.UNKNOWN: ("Unknown", "neutral"),
}
RECORDS_LIVE: Final = "Each row's outcome shows here when Salesforce finishes the job."
#: INT-124: a number Salesforce didn't report, shown in its place; never 0.
BLANK: Final = "blank"
SAID_BLANK_NOTE: Final = (
    '"blank" means Salesforce didn\'t report that number for the part. It is never shown as 0.'
)
SAID_CALL_NOTE: Final = (
    "Every call names the app as DataLoaderPP, so your admin can find it in event logs."
)
SAID_MESSAGE_NOTE: Final = (
    "It can quote record values, so it stays on this computer and never goes in the app log."
)
THIS_JOB: Final = "This job"
_STAMP: Final = "%d %b %H:%M:%S"


def code_meaning(code: str | None) -> str:
    """What an error code usually means, or where to read about it."""
    if code is None:
        return "Salesforce gave no error code for these rows."
    return CODE_MEANINGS.get(code, UNLISTED_MEANING)


class JobsPort(Protocol):
    def recover(
        self, workspace_id: str, *, active_client: str | None
    ) -> Iterable[RecoveryItem]: ...
    def list(self, workspace_id: str, *, active_client: str | None) -> builtins.list[JobRecord]: ...
    def get(self, workspace_id: str, job_id: str, *, active_client: str | None) -> JobRecord: ...
    def request_cancel(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> JobRecord: ...
    def parts(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> tuple[JobRecord, ...]: ...
    def diagnosis(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> JobDiagnosis | None: ...
    def diagnosis_message(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> str | None: ...


class PlansPort(Protocol):
    def show(self, workspace_id: str, plan_id: str, *, active_client: str | None) -> PlanView: ...


class ReconcilePort(Protocol):
    def reconcile(
        self,
        workspace_id: str,
        job_id: str,
        *,
        target: IngestTarget | None = None,
        upload: IngestUpload | None = None,
        active_client: str | None,
    ) -> Reconciliation: ...
    def create_retry(
        self,
        workspace_id: str,
        job_id: str,
        *,
        codes: frozenset[str] | None = None,
        target: IngestTarget | None = None,
        upload: IngestUpload | None = None,
        active_client: str | None,
    ) -> RetryTable: ...
    def reveal(
        self, workspace_id: str, job_id: str, rows: tuple[int, ...], *, active_client: str | None
    ) -> RevealedRows: ...


class DropOffPort(Protocol):
    def for_job(
        self,
        workspace_id: str,
        job_id: str,
        *,
        reconciliation: Reconciliation | None = None,
        active_client: str | None,
    ) -> DropOffTrace: ...


class UploadsPort(Protocol):
    """Rebuilds an ended Bulk job's target and upload from its plan and checks them against
    what the job sent (INT-071); reads the schema saved on this computer, sends nothing."""

    def rebuild_bulk(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> tuple[IngestTarget, IngestUpload]: ...


class ExportPort(Protocol):
    """Saves an ended job's successes or failures as a file (INT-130)."""

    def check(self, workspace_id: str, job_id: str, *, active_client: str | None) -> None: ...
    def save(
        self,
        workspace_id: str,
        job_id: str,
        kind: ResultFileKind,
        out: Path,
        fmt: ResultFormat,
        *,
        target: IngestTarget | None = None,
        upload: IngestUpload | None = None,
        overwrite: bool = False,
        active_client: str | None,
    ) -> SavedResults: ...


class RecoveryPort(Protocol):
    """Settles Bulk jobs a closed app left behind (INT-127, INT-132)."""

    def unsent(self, workspace_id: str, *, active_client: str | None) -> tuple[str, ...]: ...
    def mark_not_sent(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> JobRecord: ...
    def keep_watching(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> JobRecord: ...


class RegistryPort(Protocol):
    def get_client(self, client_id: str) -> Client: ...
    def get_family(self, family_id: str) -> OrgFamily: ...
    def get_environment(self, environment_id: str) -> Environment: ...


@dataclass(frozen=True, slots=True)
class JobRow:
    """One line of the job list."""

    job_id: str
    title: str
    environment: str
    state_text: str
    tone: str
    live: bool
    created: str
    state_word: str = ""
    icon: str = ""
    chip: str = "neutral"
    api: str = ""

    @property
    def search_text(self) -> str:
        """What a search matches (INT-064): title, environment, state, API and start time."""
        parts = (self.title, self.environment, self.state_word, self.api, self.created)
        return " ".join(parts).casefold()


def matches(row: JobRow, text: str) -> bool:
    """Whether every word of ``text`` is in the row's search text; an empty search keeps all."""
    haystack = row.search_text
    return all(word in haystack for word in text.casefold().split())


@dataclass(frozen=True, slots=True)
class Stage:
    """One step of a job's way (INT-064): reached or not, the current one, and when."""

    name: str
    reached: bool
    current: bool
    tone: str
    at: str


@dataclass(frozen=True, slots=True)
class TimelineLine:
    """One journal event in words (INT-064)."""

    at: str
    state: str
    what: str
    counts: str
    tone: str


@dataclass(frozen=True, slots=True)
class ArtifactLine:
    """One result file the job stored in the workspace (INT-064)."""

    kind: str
    rows: int
    stored_as: str

    @property
    def rows_text(self) -> str:
        return f"{self.rows:,} {'row' if self.rows == 1 else 'rows'}"


@dataclass(frozen=True, slots=True)
class RecordLine:
    """One reconciled row (INT-064): its number, outcome, Salesforce ID and error codes.
    Never a field value; those need Reveal."""

    row: int
    outcome: str
    tone: str
    record_id: str
    errors: str


@dataclass(frozen=True, slots=True)
class Counts:
    planned: int
    committed: int
    failed: int
    not_sent: int
    unknown: int


@dataclass(frozen=True, slots=True)
class GroupView:
    """One error group: the field and code, its rows and what the code usually means."""

    field: str | None
    code: str | None
    rows: tuple[int, ...]
    meaning: str

    @property
    def code_text(self) -> str:
        return self.code or "No code"

    @property
    def field_text(self) -> str:
        return self.field or "—"


@dataclass(frozen=True, slots=True)
class DiagnosisRow:
    """One part's row in "What Salesforce said about each part" (INT-124). It never holds
    Salesforce's message, only whether there is one."""

    job_id: str
    part: str
    retries: str
    total: str
    api: str
    automation: str
    run_as: str
    message: str
    has_message: bool

    def cells(self) -> tuple[str, ...]:
        return (
            self.part,
            self.retries,
            self.total,
            self.api,
            self.automation,
            self.run_as,
            self.message,
        )


def _number(value: int | None) -> str:
    return BLANK if value is None else f"{value:,}"


def _seconds(ms: int | None) -> str:
    return BLANK if ms is None else f"{ms / 1000:.1f} s"


def diagnosis_row(job_id: str, part: str, found: JobDiagnosis) -> DiagnosisRow:
    """A part's row, in words, from what Salesforce said (INT-124)."""
    run_as = ", ".join(word for word in (found.job_type, found.concurrency_mode) if word)
    has_message = found.message_artifact_id is not None
    return DiagnosisRow(
        job_id=job_id,
        part=part,
        retries=_number(found.retries),
        total=_seconds(found.total_processing_ms),
        api=_seconds(found.api_active_processing_ms),
        automation=_seconds(found.apex_processing_ms),
        run_as=run_as or BLANK,
        message="Yes, below" if has_message else "None",
        has_message=has_message,
    )


@dataclass(frozen=True, slots=True)
class SaveState:
    """What Save successes… and Save failures… offer for one job (INT-130): each file's
    rows and, when a button is off, why ("" when it is on)."""

    successes: int = 0
    failures: int = 0
    successes_off: str = ""
    failures_off: str = ""

    def rows(self, kind: ResultFileKind) -> int:
        return self.successes if kind is ResultFileKind.SUCCESSES else self.failures

    def off(self, kind: ResultFileKind) -> str:
        return self.successes_off if kind is ResultFileKind.SUCCESSES else self.failures_off

    def excel(self, kind: ResultFileKind) -> bool:
        """Whether the file fits an Excel sheet."""
        return self.rows(kind) <= EXCEL_ROW_LIMIT

    def tip(self, kind: ResultFileKind) -> str:
        reason = self.off(kind)
        if reason:
            return reason
        rows = self.rows(kind)
        words = f"{rows:,} row" if rows == 1 else f"{rows:,} rows"
        excel = "" if self.excel(kind) else f" {EXCEL_OFF}"
        return f"Saves {words} as a CSV or Excel file you pick.{excel}"


@dataclass(frozen=True, slots=True)
class JobDetail:
    """Everything the page shows about one job, from its own journal and plan."""

    job_id: str
    title: str
    state_text: str
    tone: str
    api_text: str
    target: str
    production: bool
    target_badge: str
    org_id: str
    plan_hash: str
    approved: str
    counts: Counts
    accounting: str
    groups: tuple[GroupView, ...]
    errors_note: str
    can_cancel: bool
    can_retry: bool
    live: bool
    retention_note: str
    values_hidden: bool = True
    outcome: str = ""
    outcome_line: str = ""
    chip: str = "neutral"
    icon: str = ""
    error_rows: int = 0
    distribution: tuple[tuple[str, float], ...] = ()
    stages: tuple[Stage, ...] = ()
    timeline: tuple[TimelineLine, ...] = ()
    artifacts: tuple[ArtifactLine, ...] = ()
    records: tuple[RecordLine, ...] = ()
    records_note: str = ""
    #: INT-119: a heading and one line per part when the load went as several Bulk jobs.
    parts_heading: str = ""
    parts: tuple[str, ...] = ()
    #: INT-124: what Salesforce said about each part (or the job), and the hints by part.
    diagnoses: tuple[DiagnosisRow, ...] = ()
    diagnosis_hints: tuple[str, ...] = ()
    #: INT-130: what Save successes… and Save failures… offer.
    save: SaveState = SaveState(successes_off=_NOT_ENDED, failures_off=_NOT_ENDED)
    #: INT-131: why Review in Advisor is off ("" when it is on).
    review_off: str = REVIEW_RUNNING
    #: INT-133: where every row went, or why that can't be shown.
    drop_off: DropOffView | None = None
    drop_off_note: str = NO_TRACE
    #: INT-127 and INT-132: why a reopened Bulk job is as it is, and Keep watching.
    recovery_note: str = ""
    can_watch: bool = False
    watch_note: str = ""

    @property
    def review_tip(self) -> str:
        return self.review_off or REVIEW_TIP


def part_line(part: JobRecord) -> str:
    """One part of a load sent as several Bulk jobs, in words (INT-119)."""
    header, job = part.header, part.job
    if job.state is S.APPROVED:
        rows = "row" if header.expected == 1 else "rows"
        return f"Part {header.part} of {header.parts}: not started · {header.expected:,} {rows}"
    words = (
        f"Part {header.part} of {header.parts}: {job.state.value} · {job.succeeded:,} "
        f"committed, {job.failed:,} failed, {job.unprocessed:,} not sent of {header.expected:,}"
    )
    return words + (f" · Salesforce job {job.remote_job_id}" if job.remote_job_id else "")


def _state_text(record: JobRecord) -> str:
    state = record.last.state
    words = _WORDS[state]
    if state is S.PARTIAL:
        words = f"{words} {record.last.succeeded:,} of {record.header.expected:,}"
    elif state is S.UNKNOWN:
        why = _UNKNOWN_WHY.get(record.last.reason)
        if why:
            words = f"{words}, {why}"
    elif marked_not_sent(record):
        words = NOT_SENT_STATE
    return f"{_SYMBOLS[state]} {words}"


def job_state_text(record: JobRecord) -> str:
    """The state with its symbol, as the Jobs list shows it (the Advisor's review, INT-131)."""
    return _state_text(record)


def _state_word(record: JobRecord) -> str:
    """The state in words, without its symbol (INT-064)."""
    return _state_text(record).split(" ", 1)[1]


def _stamp(event: JobEvent) -> str:
    return event.at.astimezone().strftime(_STAMP)


def _counts_line(counts: Counts) -> str:
    line = (
        f"{counts.committed:,} committed · {counts.failed:,} failed · {counts.not_sent:,} not sent"
    )
    return f"{line} · {counts.unknown:,} unknown" if counts.unknown else line


def _outcome(title: str, state: JobState) -> str:
    """The outcome headline for the selected job (INT-064)."""
    words = {
        S.APPROVED: f"{title} is approved and not sent yet",
        S.SUBMITTING: f"{title} is being sent",
        S.RUNNING: f"{title} is running",
        S.CANCEL_REQUESTED: f"Cancel requested for {title}",
        S.COLLECTING: f"{title} is collecting its results",
        S.SUCCEEDED: f"{title} completed",
        S.PARTIAL: f"{title} completed with errors",
        S.FAILED: f"{title} failed",
        S.UNKNOWN: f"{title} has an unknown outcome",
    }
    return words.get(state, title)


def _distribution(counts: Counts, live: bool) -> tuple[tuple[str, float], ...]:
    if live or counts.planned <= 0:
        return ()
    total = counts.planned
    return (
        ("success", counts.committed / total),
        ("danger", counts.failed / total),
        ("warning", counts.not_sent / total),
        ("neutral", counts.unknown / total),
    )


def _stages(record: JobRecord) -> tuple[Stage, ...]:
    """Approved, Sending, Running, Collecting results and the outcome, each with the time of
    the first event that reached it (INT-064)."""
    state = record.last.state
    ended = state in _ENDED
    made: list[Stage] = []
    for name, states in _STAGES:
        first = next((e for e in record.events if e.state in states), None)
        current = not ended and state in states
        tone = "info" if current else "success"
        made.append(Stage(name, first is not None, current, tone, _stamp(first) if first else ""))
    if ended:
        made.append(
            Stage(_WORDS[state], True, True, _CHIPS.get(state, "neutral"), _stamp(record.last))
        )
    else:
        made.append(Stage(_OUTCOME_STAGE, False, False, "neutral", ""))
    if state is S.APPROVED:
        made[0] = Stage(made[0].name, True, True, "info", made[0].at)
    return tuple(made)


def _event_counts(event: JobEvent) -> str:
    if event.state in _ENDED and (event.succeeded or event.failed or event.unprocessed):
        return (
            f"{event.succeeded:,} committed · {event.failed:,} failed · "
            f"{event.unprocessed:,} not sent"
        )
    if event.submitted:
        return f"{event.submitted:,} {'row' if event.submitted == 1 else 'rows'} sent"
    return ""


def _timeline(record: JobRecord) -> tuple[TimelineLine, ...]:
    return tuple(
        TimelineLine(
            at=_stamp(event),
            state=_WORDS.get(event.state, event.state.value),
            what=_REASON_WORDS.get(event.reason, event.reason.value.replace("_", " ")),
            counts=_event_counts(event),
            tone=_CHIPS.get(event.state, "neutral"),
        )
        for event in record.events
    )


def _artifacts(record: JobRecord) -> tuple[ArtifactLine, ...]:
    return tuple(
        ArtifactLine(
            kind=_RESULT_WORDS[result.kind], rows=result.rows, stored_as=result.artifact_id
        )
        for result in record.results
    )


def _errors_text(result: RowResult) -> str:
    parts: list[str] = []
    for error in result.errors:
        code = error.code or "No code"
        parts.append(f"{code} ({', '.join(error.fields)})" if error.fields else code)
    return "; ".join(parts)


def _records(reconciliation: Reconciliation | None) -> tuple[RecordLine, ...]:
    if reconciliation is None:
        return ()
    lines: list[RecordLine] = []
    for result in reconciliation.rows:
        words, tone = RECORD_OUTCOMES[result.outcome]
        lines.append(
            RecordLine(
                row=result.row,
                outcome=words,
                tone=tone,
                record_id=result.record_id or "",
                errors=_errors_text(result),
            )
        )
    return tuple(lines)


def _rows_of(reconciliation: Reconciliation, group: ErrorGroup) -> tuple[int, ...]:
    rows: list[int] = []
    for result in reconciliation.rows:
        if result.outcome not in (RowOutcome.FAILED, RowOutcome.ROLLED_BACK):
            continue
        if not result.errors:
            if group.field is None and group.code is None:
                rows.append(result.row)
            continue
        for error in result.errors:
            fields: Iterable[str | None] = error.fields or (None,)
            if error.code == group.code and group.field in fields:
                rows.append(result.row)
                break
    return tuple(rows)


def _accounting(counts: Counts, live: bool) -> str:
    if live:
        return LIVE_COUNTS
    known = f"{counts.committed:,} + {counts.failed:,} + {counts.not_sent:,}"
    if counts.unknown == 0:
        return f"{known} = {counts.planned:,}. Every row is accounted for."
    return (
        f"{known} + {counts.unknown:,} unknown = {counts.planned:,}. "
        f"{counts.unknown:,} rows have no known outcome yet; nothing is sent again for them."
    )


class JobsPresenter:
    """The Jobs page's state over the job, plan and reconcile services and the registry."""

    def __init__(
        self,
        jobs: JobsPort,
        plans: PlansPort,
        reconciler: ReconcilePort,
        registry: RegistryPort,
        uploads: UploadsPort | None = None,
        exporter: ExportPort | None = None,
        drop_off: DropOffPort | None = None,
        recovery: RecoveryPort | None = None,
        auto_watch: Callable[[], bool] | None = None,
    ) -> None:
        self._jobs = jobs
        self._drop_off = drop_off
        self._recovery = recovery
        self._auto_watch = auto_watch
        #: INT-132: Bulk jobs this window found left running at Salesforce, not watched.
        self._unwatched: set[str] = set()
        #: The job Keep watching is watching now, and what the last watch said.
        self.watching: str | None = None
        self.watch_message: str = ""
        #: The job the last watch message is about.
        self._said_for: str | None = None
        #: How many lost Bulk jobs this window marked as not sent (INT-127).
        self._marked = 0
        self._plans = plans
        self._reconciler = reconciler
        self._registry = registry
        self._uploads = uploads
        self._exporter = exporter
        #: The file saved last, for Show in folder (INT-130); never logged.
        self.saved_path: Path | None = None
        #: The last Bulk job's rebuilt target and upload, kept for its retry (INT-071).
        self._upload: tuple[str, IngestTarget, IngestUpload] | None = None
        self._workspace: str | None = None
        self._client: str | None = None
        self._recovered: set[str] = set()
        self._revealed: set[str] = set()
        self._reconciled: dict[str, Reconciliation] = {}
        self.rows: tuple[JobRow, ...] = ()
        self.detail: JobDetail | None = None
        self.retry_table: RetryTable | None = None
        self.problem: str | None = None

    # Workspace

    @property
    def workspace_id(self) -> str | None:
        return self._workspace

    @property
    def empty_text(self) -> str:
        return NO_WORKSPACE if self._workspace is None else NO_JOBS

    @property
    def live_count(self) -> int:
        return sum(1 for row in self.rows if row.live)

    def show_workspace(self, workspace_id: str | None, client_id: str | None) -> None:
        """Show a workspace's jobs. The first time a workspace opens in this window, jobs
        left Submitting become Unknown; nothing is ever sent again."""
        changed = workspace_id != self._workspace or client_id != self._client
        self._workspace = workspace_id
        self._client = client_id
        if changed:
            self.detail = None
            self.retry_table = None
            self._reconciled.clear()
            self._upload = None
            self._unwatched.clear()
            self._marked = 0
            self.watch_message = ""
        if workspace_id is not None and workspace_id not in self._recovered:
            self._recovered.add(workspace_id)
            try:
                items = tuple(self._jobs.recover(workspace_id, active_client=client_id))
            except DataLoaderError as error:
                self.problem = str(error)
            else:
                self._settle(workspace_id, client_id, items)
        self.refresh()

    # INT-127 and INT-132

    def _settle(
        self, workspace_id: str, client_id: str | None, items: tuple[RecoveryItem, ...]
    ) -> None:
        """Mark lost Bulk jobs that never uploaded as not sent, and note the Bulk jobs left
        running at Salesforce for Keep watching. Nothing is sent and no part is started."""
        if self._recovery is None:
            return
        scope = {"active_client": client_id}
        marked: set[str] = set()
        try:
            unsent = self._recovery.unsent(workspace_id, **scope)
        except DataLoaderError as error:
            self.problem = str(error)
            unsent = ()
        for job_id in unsent:
            try:
                record = self._recovery.mark_not_sent(workspace_id, job_id, **scope)
            except DataLoaderError as error:
                self.problem = str(error)
                continue
            marked.add(record.header.parent_id or record.header.id)
        left: set[str] = set()
        for item in items:
            if item.action is not RecoveryAction.RESUME_MONITORING:
                continue
            try:
                record = self._jobs.get(workspace_id, item.job.id, **scope)
            except DataLoaderError:
                continue
            if record.header.api is JobApi.BULK_INGEST:
                left.add(record.header.parent_id or record.header.id)
        self._unwatched = left - marked
        self._marked = len(marked)

    @property
    def notice(self) -> str:
        """The banner over the list after reopening (INT-127, INT-132); "" for none."""
        notices = []
        if self._marked:
            notices.append(not_sent_notice(self._marked))
        if self._unwatched:
            notices.append(left_notice(len(self._unwatched)))
        return "\n".join(notices)

    def _not_watched(self, record: JobRecord) -> bool:
        return (
            record.header.id in self._unwatched
            and record.header.id != self.watching
            and record.last.state in LIVE
        )

    @property
    def auto_watch_ids(self) -> tuple[str, ...]:
        """The jobs to start watching by themselves when the setting is on (INT-132)."""
        if self._auto_watch is None or self._recovery is None or not self._auto_watch():
            return ()
        return tuple(sorted(self._unwatched))

    def start_watching(self, job_id: str) -> Callable[[], JobRecord] | None:
        """The call that watches ``job_id`` to its end, for the page's worker; None when
        there is nothing to watch. It never sends the rows again."""
        workspace_id, client_id, recovery = self._workspace, self._client, self._recovery
        if workspace_id is None or recovery is None or self.watching is not None:
            return None
        self.watching = job_id
        self.watch_message = WATCHING
        self._said_for = job_id

        def watch() -> JobRecord:
            return recovery.keep_watching(workspace_id, job_id, active_client=client_id)

        return watch

    def watch_ended(self, job_id: str, error: BaseException | None = None) -> None:
        """After the watch call returns or raises: the outcome, or why it stopped."""
        self.watching = None
        if error is None:
            self._unwatched.discard(job_id)
            self.watch_message = ""
        elif isinstance(error, JobRunningError):
            self._unwatched.discard(job_id)
            self.watch_message = WATCH_HELD
        elif isinstance(error, DataLoaderError):
            self.watch_message = str(error)
        else:
            raise error
        self.refresh()

    def refresh(self) -> None:
        """Read the list again and the selected job's detail."""
        if self._workspace is None:
            self.rows = ()
            self.detail = None
            return
        try:
            records = self._jobs.list(self._workspace, active_client=self._client)
        except DataLoaderError as error:
            self.problem = str(error)
            self.rows = ()
            return
        ordered = sorted(records, key=lambda r: (r.header.created_at, r.header.id), reverse=True)
        self.rows = tuple(self._row(record) for record in ordered)
        if self.detail is not None:
            keep = self.detail.job_id
            self.detail = None
            if any(row.job_id == keep for row in self.rows):
                self.select(keep)

    def _plan(self, record: JobRecord) -> PlanView:
        assert self._workspace is not None  # noqa: S101 - a job is read inside a workspace
        return self._plans.show(self._workspace, record.header.plan_id, active_client=self._client)

    def _title(self, view: PlanView) -> str:
        return f"{view.plan.operation.value.capitalize()} to {view.environment.alias}"

    def _row(self, record: JobRecord) -> JobRow:
        try:
            view = self._plan(record)
            title, environment = self._title(view), view.environment.alias
        except DataLoaderError:
            title, environment = "Job", ""
        state = record.last.state
        api = _API_SHORT[record.header.api]
        count = len(self._parts(record))
        return JobRow(
            job_id=record.header.id,
            title=title,
            environment=environment,
            state_text=self._state_text(record),
            tone=_TONES.get(state, "neutral"),
            live=state in LIVE,
            created=record.header.created_at.astimezone().strftime("%d %b %H:%M"),
            state_word=self._state_text(record).split(" ", 1)[1],
            icon=STATE_ICONS.get(state, "circle-dashed"),
            chip=_CHIPS.get(state, "neutral"),
            api=f"{api} · {count} parts" if count else api,
        )

    def _state_text(self, record: JobRecord) -> str:
        if self._not_watched(record):
            return f"{_SYMBOLS[S.RUNNING]} {NOT_WATCHED_STATE}"
        return _state_text(record)

    def _parts(self, record: JobRecord) -> tuple[JobRecord, ...]:
        if self._workspace is None or record.header.api is not JobApi.BULK_INGEST:
            return ()
        try:
            return self._jobs.parts(self._workspace, record.header.id, active_client=self._client)
        except DataLoaderError:
            return ()

    # Detail

    def select(self, job_id: str) -> JobDetail | None:
        """Show one job. The target is always the job's own plan target (ENV-08)."""
        if self._workspace is None:
            return None
        self.retry_table = None
        record = self._jobs.get(self._workspace, job_id, active_client=self._client)
        view = self._plan(record)
        environment = view.environment
        production = environment.expected_type is ExpectedType.PRODUCTION
        family = self._registry.get_family(environment.org_family_id)
        client = self._registry.get_client(family.client_id)
        state = record.last.state
        live = state in LIVE
        reconciliation, note = self._reconciliation(record)
        counts = self._counts(record, reconciliation)
        parts = self._parts(record)
        diagnoses, hints = self._diagnoses(record, parts)
        groups: tuple[GroupView, ...] = ()
        if reconciliation is not None:
            groups = tuple(
                GroupView(
                    field=group.field,
                    code=group.code,
                    rows=_rows_of(reconciliation, group),
                    meaning=code_meaning(group.code),
                )
                for group in group_errors(reconciliation)
            )
            if not groups:
                note = NO_ERRORS
        can_retry = reconciliation is not None and (counts.failed + counts.not_sent) > 0
        retention = (
            RETENTION_NOTE if record.header.api is JobApi.BULK_INGEST and record.results else ""
        )
        title = self._title(view)
        if reconciliation is not None:
            records_note = ""
        elif live:
            records_note = RECORDS_LIVE
        else:
            records_note = note or RECORDS_LIVE
        not_watched = self._not_watched(record)
        if not_watched:
            recovery_note = NOT_WATCHED_NOTE
        elif marked_not_sent(record) or any(marked_not_sent(part) for part in parts):
            recovery_note = NOT_SENT_NOTE
        else:
            recovery_note = ""
        said = self.watch_message if job_id == self._said_for else ""
        if job_id == self.watching:
            watch_note = WATCHING
        elif not_watched:
            watch_note = said or KEEP_WATCHING_TIP
        else:
            watch_note = said
        self.detail = JobDetail(
            job_id=job_id,
            title=title,
            state_text=self._state_text(record),
            tone=_TONES.get(state, "neutral"),
            api_text=_API_WORDS[record.header.api],
            target=_PATH.join((client.display_name, family.display_name, environment.alias)),
            production=production,
            target_badge="Production" if production else environment.expected_type.value.title(),
            org_id=view.plan.target_org_id,
            plan_hash=record.header.plan_hash[:SHORT_HASH],
            approved=self._approved(view, record),
            counts=counts,
            accounting=_accounting(counts, live),
            groups=groups,
            errors_note=note,
            can_cancel=state is S.RUNNING and record.header.api is JobApi.BULK_INGEST,
            can_retry=can_retry,
            live=live,
            retention_note=retention,
            values_hidden=job_id not in self._revealed,
            outcome=_outcome(title, state),
            outcome_line="" if live or state is S.APPROVED else _counts_line(counts),
            chip=_CHIPS.get(state, "neutral"),
            icon=STATE_ICONS.get(state, "circle-dashed"),
            error_rows=counts.failed if reconciliation is not None else 0,
            distribution=_distribution(counts, live),
            stages=_stages(record),
            timeline=_timeline(record),
            artifacts=_artifacts(record),
            records=_records(reconciliation),
            records_note=records_note,
            parts_heading=self._parts_heading(record, parts),
            parts=tuple(part_line(part) for part in parts),
            diagnoses=diagnoses,
            diagnosis_hints=hints,
            save=(save := self._save_state(record, reconciliation, note)),
            review_off=self._review_off(record, save),
            recovery_note=recovery_note,
            can_watch=not_watched and self._recovery is not None and self.watching is None,
            watch_note=watch_note,
        )
        trace, why = self._trace(job_id, reconciliation)
        self.detail = replace(self.detail, drop_off=trace, drop_off_note=why)
        return self.detail

    def _trace(
        self, job_id: str, reconciliation: Reconciliation | None
    ) -> tuple[DropOffView | None, str]:
        """The job's drop-off view (INT-133), or why there is none."""
        if self._drop_off is None or self._workspace is None:
            return None, TRACE_OFF
        try:
            trace = self._drop_off.for_job(
                self._workspace,
                job_id,
                reconciliation=reconciliation,
                active_client=self._client,
            )
        except DataLoaderError as error:
            return None, str(error)
        return drop_off_view(trace), ""

    @staticmethod
    def _review_off(record: JobRecord, save: SaveState) -> str:
        """Why Review in Advisor is off for this job, or "" (INT-131, board 32)."""
        if record.header.parent_id is not None:
            return REVIEW_PART
        if record.last.state not in _ENDED:
            return REVIEW_RUNNING
        if save.failures_off == NO_FAILURES:
            return REVIEW_NOTHING
        return save.failures_off

    def _save_state(
        self, record: JobRecord, reconciliation: Reconciliation | None, note: str
    ) -> SaveState:
        """What each Save button offers, or why it is off."""
        off = ""
        if self._exporter is None:
            off = "Saving results isn't available in this window."
        elif record.last.state not in _ENDED:
            off = _NOT_ENDED
        else:
            assert self._workspace is not None  # noqa: S101 - checked by select
            try:
                self._exporter.check(self._workspace, record.header.id, active_client=self._client)
            except ResultExportError as error:
                off = error.message
            except DataLoaderError as error:
                off = str(error)
            if not off and reconciliation is None:
                off = note or BULK_ERRORS
        if off or reconciliation is None:
            return SaveState(successes_off=off, failures_off=off)
        counts = result_counts(reconciliation)
        return SaveState(
            successes=counts.successes,
            failures=counts.failures,
            successes_off="" if counts.successes else NO_SUCCESSES,
            failures_off="" if counts.failures else NO_FAILURES,
        )

    def _diagnoses(
        self, record: JobRecord, parts: tuple[JobRecord, ...]
    ) -> tuple[tuple[DiagnosisRow, ...], tuple[str, ...]]:
        """Each part's row (or the job's own, sent as one) and the hints, named by part."""
        assert self._workspace is not None  # noqa: S101 - a job is read inside a workspace
        named = (
            [(part.header.id, f"{part.header.part} of {part.header.parts}") for part in parts]
            if parts
            else [(record.header.id, THIS_JOB)]
        )
        rows: list[DiagnosisRow] = []
        hints: list[str] = []
        for job_id, part in named:
            try:
                found = self._jobs.diagnosis(self._workspace, job_id, active_client=self._client)
            except DataLoaderError:
                found = None
            if found is None:
                continue
            rows.append(diagnosis_row(job_id, part, found))
            who = "This job" if part == THIS_JOB else f"Part {part.split(' of ', 1)[0]}"
            hints.extend(f"{who}: {hint.text}" for hint in job_hints(found))
        return tuple(rows), tuple(hints)

    def diagnosis_message(self, job_id: str) -> str | None:
        """Salesforce's message about one part, read from its restricted file now, for the
        person to read on this computer. Never logged (INT-124)."""
        if self._workspace is None:
            return None
        return self._jobs.diagnosis_message(self._workspace, job_id, active_client=self._client)

    @staticmethod
    def _parts_heading(record: JobRecord, parts: tuple[JobRecord, ...]) -> str:
        header = record.header
        if parts:
            return f"Sent as {len(parts)} Bulk jobs, one after another"
        if header.parent_id is not None:
            return f"Part {header.part} of {header.parts} of a larger load"
        return ""

    def _reconciliation(self, record: JobRecord) -> tuple[Reconciliation | None, str]:
        if record.last.state not in _ENDED:
            return None, ""
        bulk = record.header.api is JobApi.BULK_INGEST
        if bulk and self._uploads is None:
            return None, BULK_ERRORS
        job_id = record.header.id
        if job_id not in self._reconciled:
            assert self._workspace is not None  # noqa: S101 - checked by select
            try:
                target, upload = self._rebuilt(job_id) if bulk else (None, None)
                self._reconciled[job_id] = self._reconciler.reconcile(
                    self._workspace,
                    job_id,
                    target=target,
                    upload=upload,
                    active_client=self._client,
                )
            except DataLoaderError as error:
                return None, str(error)
        return self._reconciled[job_id], ""

    def _rebuilt(self, job_id: str) -> tuple[IngestTarget, IngestUpload]:
        """A Bulk job's target and upload, rebuilt once and kept for the last job only."""
        if self._upload is None or self._upload[0] != job_id:
            assert self._workspace is not None  # noqa: S101 - checked by select
            assert self._uploads is not None  # noqa: S101 - checked by _reconciliation
            target, upload = self._uploads.rebuild_bulk(
                self._workspace, job_id, active_client=self._client
            )
            self._upload = (job_id, target, upload)
        return self._upload[1], self._upload[2]

    @staticmethod
    def _counts(record: JobRecord, reconciliation: Reconciliation | None) -> Counts:
        planned = record.header.expected
        if reconciliation is not None:
            failed = reconciliation.count(RowOutcome.FAILED) + reconciliation.count(
                RowOutcome.ROLLED_BACK
            )
            return Counts(
                planned=planned,
                committed=reconciliation.count(RowOutcome.COMMITTED),
                failed=failed,
                not_sent=reconciliation.count(RowOutcome.UNPROCESSED),
                unknown=reconciliation.count(RowOutcome.UNKNOWN),
            )
        last = record.last
        known = last.succeeded + last.failed + last.unprocessed
        return Counts(
            planned=planned,
            committed=last.succeeded,
            failed=last.failed,
            not_sent=last.unprocessed,
            unknown=max(planned - known, 0),
        )

    @staticmethod
    def _approved(view: PlanView, record: JobRecord) -> str:
        approval = next((a for a in view.approvals if a.id == record.header.approval_id), None)
        if approval is None:
            return "Approval not found in this workspace."
        how = (
            "typed in the terminal"
            if approval.method is ApprovalMethod.TERMINAL
            else ("typed in the app")
        )
        when = approval.approved_at.astimezone().strftime("%d %b %Y at %H:%M")
        return f"Approved by {approval.approved_by} on {when}, {how}"

    # Actions

    def cancel(self) -> str:
        """Ask for a cancel through the journal; the run aborts the Salesforce job."""
        detail = self.detail
        if detail is None or not detail.can_cancel or self._workspace is None:
            return "Only a running Bulk job can be cancelled."
        self._jobs.request_cancel(self._workspace, detail.job_id, active_client=self._client)
        self.refresh()
        self.select(detail.job_id)
        return CANCEL_ASKED

    def create_retry(self, codes: frozenset[str] | None = None) -> str:
        """Make a retry table of the rows certainly not in Salesforce. Nothing is sent."""
        detail = self.detail
        if detail is None or not detail.can_retry or self._workspace is None:
            return "This job has no rows that are safe to send again."
        record = self._jobs.get(self._workspace, detail.job_id, active_client=self._client)
        target, upload = (
            self._rebuilt(detail.job_id)
            if record.header.api is JobApi.BULK_INGEST
            else (None, None)
        )
        made = self._reconciler.create_retry(
            self._workspace,
            detail.job_id,
            codes=codes,
            target=target,
            upload=upload,
            active_client=self._client,
        )
        self.retry_table = made
        rows = made.table.row_count
        held = len(made.selection.held)
        held_text = f" {held:,} rows were held back (committed or unknown)." if held else ""
        return (
            f"Retry table made with {rows:,} rows.{held_text} Make and approve a new plan "
            "for it before it can be loaded; nothing was sent."
        )

    def save_name(self, kind: ResultFileKind) -> str:
        """The file name the save window offers: the job's title and the kind, as CSV."""
        title = self.detail.title if self.detail is not None else "Job"
        name = f"{title} {kind.value}".translate(_UNSAFE_NAME).strip(" .") or kind.value
        return f"{name}.csv"

    def save_results(self, kind: ResultFileKind, out: Path, fmt: ResultFormat) -> str:
        """Save the selected job's ``kind`` rows to ``out``, which the person picked (the
        save window has already asked before replacing a file). Returns the saved line."""
        detail = self.detail
        if detail is None or self._workspace is None or self._exporter is None:
            return "Pick a finished job first."
        reason = detail.save.off(kind)
        if reason:
            return reason
        record = self._jobs.get(self._workspace, detail.job_id, active_client=self._client)
        target, upload = (
            self._rebuilt(detail.job_id)
            if record.header.api is JobApi.BULK_INGEST
            else (None, None)
        )
        saved = self._exporter.save(
            self._workspace,
            detail.job_id,
            kind,
            out,
            fmt,
            target=target,
            upload=upload,
            overwrite=True,
            active_client=self._client,
        )
        self.saved_path = out
        noun = kind.value if saved.rows != 1 else _ONE[kind]
        folder = out.parent.name or str(out.parent)
        return f"{saved.rows:,} {noun} saved as {out.name} in {folder}."

    def needs_reveal_confirm(self) -> bool:
        return self.detail is not None and self.detail.job_id not in self._revealed

    def reveal(self, group_index: int, *, confirmed: bool = False) -> RevealedRows:
        """The values of one error group's rows, on this computer only. The first reveal of
        a job in this window needs ``confirmed``."""
        detail = self.detail
        if detail is None or self._workspace is None:
            raise PermissionError("Pick a job first.")
        if detail.job_id not in self._revealed and not confirmed:
            raise PermissionError("Confirm before values are shown.")
        group = detail.groups[group_index]
        shown = self._reconciler.reveal(
            self._workspace, detail.job_id, group.rows, active_client=self._client
        )
        self._revealed.add(detail.job_id)
        return shown


__all__ = [
    "BLANK",
    "BULK_ERRORS",
    "CANCEL_CONFIRM",
    "CLOSING_NOTE",
    "RECORDS_LIVE",
    "RECORD_OUTCOMES",
    "REVEAL_CONFIRM",
    "REVEAL_TEXT",
    "REVIEW_NOTHING",
    "REVIEW_PART",
    "REVIEW_RUNNING",
    "REVIEW_TIP",
    "SAID_BLANK_NOTE",
    "SAID_CALL_NOTE",
    "SAID_MESSAGE_NOTE",
    "SAVE_NOTE",
    "STATE_ICONS",
    "VALUES_NOTE",
    "ArtifactLine",
    "Counts",
    "DiagnosisRow",
    "GroupView",
    "JobDetail",
    "JobRow",
    "JobsPresenter",
    "RecordLine",
    "SaveState",
    "Stage",
    "TimelineLine",
    "code_meaning",
    "diagnosis_row",
    "job_state_text",
    "matches",
]
