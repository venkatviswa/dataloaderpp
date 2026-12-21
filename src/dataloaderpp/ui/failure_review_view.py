"""The Advisor's failure review, words and rules (INT-131, boards 31-32).

Qt-free. The Load page's "Review in Advisor" opens a finished job here: its failed and
unprocessed rows in groups by error code and field (or code only), with counts, shares,
input row numbers and one suggested fix per group, each naming its rule. It reads the
job's result files on this computer; it sends nothing to Salesforce and changes no data,
recipe, mapping or plan. A group's "Create retry table" goes through the Jobs page's own
retry, so saved and unknown rows are held back the same way.

Groups carry codes and field names only. Salesforce's message text can quote a record's
values, so it stays on the job's Errors tab and never reaches this view.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Protocol

from dataloaderpp.application.jobs import RetryTable
from dataloaderpp.core.bulk_ingest import IngestTarget, IngestUpload
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.failure_review import (
    NO_RULE,
    RULES_VERSION,
    FailureGroup,
    FailureGrouping,
    FailureReview,
    kind_words,
    render_review_json,
    render_review_markdown,
)
from dataloaderpp.core.journal import JobApi, JobRecord
from dataloaderpp.ui.jobs_view import job_state_text

SEGMENT_PLAN: Final = "Plan a load"
SEGMENT_REVIEW: Final = "Review a finished job"
OPENED_FROM: Final = "Opened from the Load page with Review in Advisor."
BACK: Final = "Back to the job"
GROUP_BY: Final = "Group by"
BY_FIELD: Final = "Error code and field"
BY_CODE: Final = "Error code only"
SUGGESTIONS_ONLY: Final = (
    "Suggestions only. The review reads the job's result files on this computer. It never "
    "sends anything to Salesforce and never changes your data, recipe, mapping or plan."
)
CODES_ONLY: Final = (
    "Groups use the error code and the field names Salesforce gave. Its message text can "
    "quote record values, so it stays on the job's Errors tab."
)
SAME_JOB: Final = "Same job gives the same groups. Each suggestion names its rule."
EXPORTS_HOLD: Final = (
    "Exports hold codes, field names, counts and row numbers, never a record value or "
    "Salesforce's message."
)
STATUS: Final = f"{RULES_VERSION} · no model used"
NO_JOB_TITLE: Final = "No job picked yet"
NO_JOB_HINT: Final = (
    "On the Load page, pick a finished job with failed rows and press Review in Advisor."
)
SHOW_ROWS: Final = "Show rows"
HIDE_ROWS: Final = "Hide rows"
COPY_ROWS: Final = "Copy row numbers"
HEADERS: Final = ("Error code", "Field", "Rows", "Share", "How to fix")
#: How many input row numbers a group's open row lists before "…".
ROWS_SHOWN: Final = 30


class ReviewPort(Protocol):
    """The failure review service (``FailureReviewService``)."""

    def check(self, workspace_id: str, job_id: str, *, active_client: str | None) -> None: ...
    def review(
        self,
        workspace_id: str,
        job_id: str,
        *,
        grouping: FailureGrouping = ...,
        target: IngestTarget | None = ...,
        upload: IngestUpload | None = ...,
        active_client: str | None,
    ) -> FailureReview: ...
    def retry_group(
        self,
        workspace_id: str,
        job_id: str,
        code: str,
        field: str | None,
        *,
        grouping: FailureGrouping = ...,
        target: IngestTarget | None = ...,
        upload: IngestUpload | None = ...,
        active_client: str | None,
    ) -> RetryTable: ...


class ReviewJobsPort(Protocol):
    def get(self, workspace_id: str, job_id: str, *, active_client: str | None) -> JobRecord: ...


class RebuildPort(Protocol):
    """Rebuilds an ended Bulk job's target and upload (INT-071); sends nothing."""

    def rebuild_bulk(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> tuple[IngestTarget, IngestUpload]: ...


@dataclass(frozen=True, slots=True)
class GroupRow:
    """One row of the group table."""

    code: str
    field: str | None
    field_text: str
    rows: int
    rows_text: str
    share_text: str
    fix: str
    rule: str
    has_rule: bool
    input_rows: tuple[int, ...]

    @property
    def rows_line(self) -> str:
        shown = ", ".join(str(row) for row in self.input_rows[:ROWS_SHOWN])
        more = " …" if len(self.input_rows) > ROWS_SHOWN else ""
        return f"Input rows ({self.rows:,}): {shown}{more}"

    @property
    def retry_text(self) -> str:
        return f"Create retry table of these {self.rows:,} rows…"

    @property
    def copy_text(self) -> str:
        return "\n".join(str(row) for row in self.input_rows)


@dataclass(frozen=True, slots=True)
class ReviewView:
    """What the review panel shows for one job."""

    job_line: str
    heading: str
    sub_line: str
    failed_text: str
    groups_text: str
    biggest_text: str
    suggested_text: str
    rows: tuple[GroupRow, ...]


def _share(group: FailureGroup) -> str:
    return f"{group.percent}%"


def group_row(group: FailureGroup) -> GroupRow:
    has_rule = group.rule_id is not None
    return GroupRow(
        code=group.code,
        field=group.field,
        field_text=group.field or "(none)",
        rows=group.rows,
        rows_text=f"{group.rows:,}",
        share_text=_share(group),
        fix=group.suggestion if has_rule else NO_RULE,
        rule=group.rule_id or "",
        has_rule=has_rule,
        input_rows=group.input_rows,
    )


def review_view(review: FailureReview, record: JobRecord, state_text: str) -> ReviewView:
    groups = review.groups
    biggest = groups[0]
    biggest_words = kind_words(biggest.kind).lower() if biggest.rule_id else biggest.code
    suggested = sum(1 for group in groups if group.rule_id is not None)
    parts = f" · {review.parts} parts" if review.parts else ""
    stamp = record.last.at.astimezone().strftime("%d %b %H:%M")
    return ReviewView(
        job_line=(
            f"{review.object} {review.operation.value} · {review.environment} · "
            f"{state_text}{parts} · "
            f"{review.failed:,} failed · {stamp}"
        ),
        heading=f"Why {review.failed:,} rows failed",
        sub_line=(f"{review.object} {review.operation.value} into {review.environment}{parts}"),
        failed_text=f"{review.failed:,}",
        groups_text=f"{len(groups):,}",
        biggest_text=f"{biggest.percent}% {biggest_words}",
        suggested_text=f"{suggested} of {len(groups)}",
        rows=tuple(group_row(group) for group in groups),
    )


class FailureReviewPresenter:
    """The review panel's state over the failure review service."""

    def __init__(
        self,
        review: ReviewPort,
        jobs: ReviewJobsPort,
        uploads: RebuildPort | None,
        *,
        state_text: Callable[[JobRecord], str] = job_state_text,
    ) -> None:
        self._review = review
        self._jobs = jobs
        self._uploads = uploads
        self._state_text = state_text
        self._workspace: str | None = None
        self._client: str | None = None
        self._job: str | None = None
        self._bulk: tuple[IngestTarget, IngestUpload] | None = None
        self.grouping = FailureGrouping.CODE_AND_FIELD
        self.result: FailureReview | None = None
        self.view: ReviewView | None = None
        self.problem: str | None = None

    @property
    def job_id(self) -> str | None:
        return self._job

    def set_workspace(self, workspace_id: str | None, client_id: str | None) -> None:
        if (workspace_id, client_id) != (self._workspace, self._client):
            self._job = None
            self._clear()
        self._workspace, self._client = workspace_id, client_id

    def _clear(self) -> None:
        self._bulk = None
        self.result = None
        self.view = None
        self.problem = None

    def open(self, job_id: str) -> ReviewView | None:
        """Review one finished job; on a refusal, ``problem`` says why."""
        self._job = job_id
        self._clear()
        return self._read()

    def set_grouping(self, grouping: FailureGrouping) -> ReviewView | None:
        self.grouping = grouping
        if self._job is None:
            return None
        return self._read()

    def _inputs(self, record: JobRecord) -> tuple[IngestTarget | None, IngestUpload | None]:
        if record.header.api is not JobApi.BULK_INGEST:
            return None, None
        if self._uploads is None:
            return None, None
        if self._bulk is None:
            assert self._workspace is not None  # noqa: S101 - checked by _read
            assert self._job is not None  # noqa: S101 - checked by _read
            self._bulk = self._uploads.rebuild_bulk(
                self._workspace, self._job, active_client=self._client
            )
        return self._bulk

    def _read(self) -> ReviewView | None:
        if self._workspace is None or self._job is None:
            self.problem = "Open a workspace first."
            return None
        try:
            record = self._jobs.get(self._workspace, self._job, active_client=self._client)
            target, upload = self._inputs(record)
            self.result = self._review.review(
                self._workspace,
                self._job,
                grouping=self.grouping,
                target=target,
                upload=upload,
                active_client=self._client,
            )
        except DataLoaderError as error:
            self.result, self.view = None, None
            self.problem = str(error)
            return None
        self.problem = None
        self.view = review_view(self.result, record, self._state_text(record))
        return self.view

    def retry(self, index: int) -> str:
        """A retry table of one group's rows. Nothing is sent."""
        if self.view is None or self._workspace is None or self._job is None:
            return "Review a finished job first."
        row = self.view.rows[index]
        record = self._jobs.get(self._workspace, self._job, active_client=self._client)
        target, upload = self._inputs(record)
        made = self._review.retry_group(
            self._workspace,
            self._job,
            row.code,
            row.field,
            grouping=self.grouping,
            target=target,
            upload=upload,
            active_client=self._client,
        )
        rows = made.table.row_count
        held = len(made.selection.held)
        held_text = f" {held:,} rows were held back (committed or unknown)." if held else ""
        return (
            f"Retry table made with {rows:,} rows of {row.code}.{held_text} Make and approve "
            "a new plan for it before it can be loaded; nothing was sent."
        )

    def export_text(self, kind: str) -> str:
        if self.result is None:
            return ""
        if kind == "json":
            return render_review_json(self.result)
        return render_review_markdown(self.result)

    def export(self, kind: str, path: Path) -> str:
        """Write the review as Markdown or JSON to a file the person picked."""
        text = self.export_text(kind)
        if not text:
            return "Review a finished job first."
        path.write_text(text, encoding="utf-8")
        return f"Saved the review to {path.name}."


__all__ = [
    "BACK",
    "BY_CODE",
    "BY_FIELD",
    "CODES_ONLY",
    "COPY_ROWS",
    "EXPORTS_HOLD",
    "GROUP_BY",
    "HEADERS",
    "HIDE_ROWS",
    "NO_JOB_HINT",
    "NO_JOB_TITLE",
    "OPENED_FROM",
    "SAME_JOB",
    "SEGMENT_PLAN",
    "SEGMENT_REVIEW",
    "SHOW_ROWS",
    "STATUS",
    "SUGGESTIONS_ONLY",
    "FailureReviewPresenter",
    "GroupRow",
    "RebuildPort",
    "ReviewJobsPort",
    "ReviewPort",
    "ReviewView",
    "group_row",
    "review_view",
]
