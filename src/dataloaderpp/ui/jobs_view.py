"""The Jobs page presenter (INT-042, §11.3, ENV-06, ENV-08, GUI-04, mockup 08).

Qt-free: the page in ``jobs_page.py`` draws what this presenter holds. It lists a
workspace's jobs and shows one job's own plan target, which the left panel's selection never
changes; its counts, which add up to the planned rows; its errors grouped by field and code
with what each code usually means; and three actions. Cancel asks through the journal and
the run aborts the Salesforce job at its next check; Create retry table makes a new table,
never a plan or a job; Reveal shows failed rows' values on this computer after a confirm.

When a workspace opens, jobs left Submitting by a closed app become Unknown (interrupted),
once per workspace per window, and are never sent again. Nothing here talks to Salesforce.
"""

from __future__ import annotations

import builtins
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final, Protocol

from dataloaderpp.application.jobs import RetryTable, RevealedRows
from dataloaderpp.application.plans import PlanView
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.journal import JobApi, JobReason, JobRecord
from dataloaderpp.core.models import ApprovalMethod, JobState
from dataloaderpp.core.reconcile import ErrorGroup, Reconciliation, RowOutcome, group_errors
from dataloaderpp.core.registry import Client, Environment, ExpectedType, OrgFamily

S = JobState

NO_WORKSPACE: Final = "Open a workspace to see its jobs."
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
    "Errors and retry for a Bulk job need its upload rebuilt from the connected schema, "
    "which comes with connecting to the org."
)
RETENTION_NOTE: Final = (
    "Salesforce keeps a Bulk job's results for 7 days. DataLoader++ already keeps a copy of "
    "them in this workspace."
)
NO_ERRORS: Final = "No failed rows."
LIVE_COUNTS: Final = "The counts fill in when Salesforce finishes the job."
_PATH: Final = " \u203a "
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


def code_meaning(code: str | None) -> str:
    """What an error code usually means, or where to read about it."""
    if code is None:
        return "Salesforce gave no error code for these rows."
    return CODE_MEANINGS.get(code, UNLISTED_MEANING)


class JobsPort(Protocol):
    def recover(self, workspace_id: str, *, active_client: str | None) -> object: ...
    def list(self, workspace_id: str, *, active_client: str | None) -> builtins.list[JobRecord]: ...
    def get(self, workspace_id: str, job_id: str, *, active_client: str | None) -> JobRecord: ...
    def request_cancel(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> JobRecord: ...


class PlansPort(Protocol):
    def show(self, workspace_id: str, plan_id: str, *, active_client: str | None) -> PlanView: ...


class ReconcilePort(Protocol):
    def reconcile(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> Reconciliation: ...
    def create_retry(
        self,
        workspace_id: str,
        job_id: str,
        *,
        codes: frozenset[str] | None = None,
        active_client: str | None,
    ) -> RetryTable: ...
    def reveal(
        self, workspace_id: str, job_id: str, rows: tuple[int, ...], *, active_client: str | None
    ) -> RevealedRows: ...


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


def _state_text(record: JobRecord) -> str:
    state = record.last.state
    words = _WORDS[state]
    if state is S.PARTIAL:
        words = f"{words} {record.last.succeeded:,} of {record.header.expected:,}"
    elif state is S.UNKNOWN:
        why = _UNKNOWN_WHY.get(record.last.reason)
        if why:
            words = f"{words}, {why}"
    return f"{_SYMBOLS[state]} {words}"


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
    ) -> None:
        self._jobs = jobs
        self._plans = plans
        self._reconciler = reconciler
        self._registry = registry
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
        if workspace_id is not None and workspace_id not in self._recovered:
            self._recovered.add(workspace_id)
            try:
                self._jobs.recover(workspace_id, active_client=client_id)
            except DataLoaderError as error:
                self.problem = str(error)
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
        return JobRow(
            job_id=record.header.id,
            title=title,
            environment=environment,
            state_text=_state_text(record),
            tone=_TONES.get(state, "neutral"),
            live=state in LIVE,
            created=record.header.created_at.astimezone().strftime("%d %b %H:%M"),
        )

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
        can_retry = (
            reconciliation is not None
            and record.header.api is JobApi.REST_COLLECTIONS
            and (counts.failed + counts.not_sent) > 0
        )
        retention = (
            RETENTION_NOTE if record.header.api is JobApi.BULK_INGEST and record.results else ""
        )
        self.detail = JobDetail(
            job_id=job_id,
            title=self._title(view),
            state_text=_state_text(record),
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
        )
        return self.detail

    def _reconciliation(self, record: JobRecord) -> tuple[Reconciliation | None, str]:
        if record.header.api is JobApi.BULK_INGEST:
            return None, BULK_ERRORS
        if record.last.state not in _ENDED:
            return None, ""
        job_id = record.header.id
        if job_id not in self._reconciled:
            assert self._workspace is not None  # noqa: S101 - checked by select
            try:
                self._reconciled[job_id] = self._reconciler.reconcile(
                    self._workspace, job_id, active_client=self._client
                )
            except DataLoaderError as error:
                return None, str(error)
        return self._reconciled[job_id], ""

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
        made = self._reconciler.create_retry(
            self._workspace, detail.job_id, codes=codes, active_client=self._client
        )
        self.retry_table = made
        rows = made.table.row_count
        held = len(made.selection.held)
        held_text = f" {held:,} rows were held back (committed or unknown)." if held else ""
        return (
            f"Retry table made with {rows:,} rows.{held_text} Make and approve a new plan "
            "for it before it can be loaded; nothing was sent."
        )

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
    "BULK_ERRORS",
    "CANCEL_CONFIRM",
    "CLOSING_NOTE",
    "REVEAL_CONFIRM",
    "REVEAL_TEXT",
    "VALUES_NOTE",
    "Counts",
    "GroupView",
    "JobDetail",
    "JobRow",
    "JobsPresenter",
    "code_meaning",
]
