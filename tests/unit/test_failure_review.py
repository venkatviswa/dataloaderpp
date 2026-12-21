"""INT-131: the Load Advisor reviews a finished job's failures. Rows are grouped by error
code and field with counts, shares and input row numbers; each group gets one fix from a
fixed rule table with a rule ID, and a code with no rule says so. Past-failure summaries
are kept only while the setting is on, warn the next scenario for the same object and
operation, and Clear removes them. Every name and value here is made up."""

from __future__ import annotations

import tracemalloc
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

import tests.plan_setup as plan_setup
from dataloaderpp.application.advisor import AdvisorService
from dataloaderpp.application.jobs import FailureReviewService, FailureSummaries, ReconcileService
from dataloaderpp.core.advisor import LineState, Section, parse_scenario
from dataloaderpp.core.failure_review import (
    NO_RULE,
    UNPROCESSED_CODE,
    FailureGrouping,
    FailureReviewNotEndedError,
    FailureReviewNothingError,
    FailureReviewPartError,
    FailureSummary,
    FixKind,
    group_failures,
    short_job,
    suggest,
    warning_text,
)
from dataloaderpp.core.journal import JobApi
from dataloaderpp.core.models import ExecutionPlan, Operation
from dataloaderpp.core.reconcile import (
    Reconciliation,
    RowError,
    RowOutcome,
    RowResult,
)
from tests.unit._workbench import ACCOUNT
from tests.unit.test_bulk_split_run import Split, SplitBulk
from tests.unit.test_collections_run import committed, failed, rolled_back
from tests.unit.test_reconcile_service import FIVE
from tests.unit.test_reconcile_service import Setup as ReconcileSetup
from tests.unit.test_send_service import Sinks, sinks

OUT = RowOutcome
SF_ID = "003000000000{:03d}AAA"


def _failed(row: int, code: str, *fields: str) -> RowResult:
    return RowResult(row=row, outcome=OUT.FAILED, errors=(RowError(code=code, fields=fields),))


def _rec(*results: RowResult) -> Reconciliation:
    return Reconciliation(rows=results)


def _saved(row: int) -> RowResult:
    return RowResult(row=row, outcome=OUT.COMMITTED, record_id=SF_ID.format(row))


# Grouping


def test_rows_group_by_code_and_field_with_counts_shares_and_input_rows() -> None:
    rec = _rec(
        _saved(1),
        _failed(2, "REQUIRED_FIELD_MISSING", "AccountId"),
        _failed(3, "INVALID_EMAIL_ADDRESS", "Email"),
        _failed(4, "REQUIRED_FIELD_MISSING", "AccountId"),
        _failed(5, "REQUIRED_FIELD_MISSING", "LastName"),
        RowResult(row=6, outcome=OUT.UNPROCESSED),
    )
    failed_rows, groups = group_failures(rec, object_name="Contact")
    assert failed_rows == 5
    assert [(g.code, g.field, g.rows, g.input_rows) for g in groups] == [
        ("REQUIRED_FIELD_MISSING", "AccountId", 2, (2, 4)),
        ("INVALID_EMAIL_ADDRESS", "Email", 1, (3,)),
        ("REQUIRED_FIELD_MISSING", "LastName", 1, (5,)),
        (UNPROCESSED_CODE, None, 1, (6,)),
    ]
    assert groups[0].share == pytest.approx(0.4)
    assert groups[0].percent == 40


def test_unprocessed_rows_form_their_own_group_and_rolled_back_rows_count_as_failed() -> None:
    rec = _rec(
        _failed(1, "UNABLE_TO_LOCK_ROW"),
        RowResult(
            row=2,
            outcome=OUT.ROLLED_BACK,
            errors=(RowError(code="ALL_OR_NONE_OPERATION_ROLLED_BACK"),),
        ),
        RowResult(row=3, outcome=OUT.ROLLED_BACK),
        RowResult(row=4, outcome=OUT.UNPROCESSED),
        RowResult(row=5, outcome=OUT.UNKNOWN),
    )
    failed_rows, groups = group_failures(rec)
    assert failed_rows == 4
    codes = {group.code: group for group in groups}
    assert set(codes) == {
        "UNABLE_TO_LOCK_ROW",
        "ALL_OR_NONE_OPERATION_ROLLED_BACK",
        "ROLLED_BACK",
        UNPROCESSED_CODE,
    }
    assert codes[UNPROCESSED_CODE].rule_id == "FIX-UNPROCESSED"
    assert codes["ROLLED_BACK"].rule_id == "FIX-ROLLBACK"


def test_grouping_by_code_only_joins_the_fields() -> None:
    rec = _rec(
        _failed(1, "REQUIRED_FIELD_MISSING", "AccountId"),
        _failed(2, "REQUIRED_FIELD_MISSING", "LastName"),
    )
    _, groups = group_failures(rec, grouping=FailureGrouping.CODE)
    assert [(g.code, g.field, g.rows) for g in groups] == [("REQUIRED_FIELD_MISSING", None, 2)]
    assert groups[0].rule_id == "FIX-REQUIRED"


def test_a_row_is_in_one_group_for_each_field_its_error_names() -> None:
    rec = _rec(_failed(1, "REQUIRED_FIELD_MISSING", "LastName", "Email"))
    failed_rows, groups = group_failures(rec)
    assert failed_rows == 1
    assert {(g.field, g.rows) for g in groups} == {("LastName", 1), ("Email", 1)}


def test_the_same_rows_give_the_same_groups() -> None:
    rec = _rec(
        _failed(3, "INVALID_EMAIL_ADDRESS", "Email"),
        _failed(1, "UNABLE_TO_LOCK_ROW"),
        _failed(2, "INVALID_EMAIL_ADDRESS", "Email"),
    )
    assert group_failures(rec) == group_failures(rec)


# The rule table


@pytest.mark.parametrize(
    ("code", "field", "rule_id", "kind"),
    [
        ("REQUIRED_FIELD_MISSING", "AccountId", "FIX-PARENT", FixKind.PARENT),
        ("REQUIRED_FIELD_MISSING", "OwnerId", "FIX-OWNER", FixKind.OWNER),
        ("REQUIRED_FIELD_MISSING", "LastName", "FIX-REQUIRED", FixKind.MAPPING),
        ("INVALID_EMAIL_ADDRESS", "Email", "FIX-EMAIL", FixKind.RECIPE),
        ("UNABLE_TO_LOCK_ROW", None, "FIX-LOCK", FixKind.LOCK),
        ("FIELD_CUSTOM_VALIDATION_EXCEPTION", "Phone", "FIX-AUTOMATION", FixKind.AUTOMATION),
        ("CANNOT_INSERT_UPDATE_ACTIVATE_ENTITY", None, "FIX-TRIGGER", FixKind.AUTOMATION),
        ("INVALID_CROSS_REFERENCE_KEY", "AccountId", "FIX-PARENT", FixKind.PARENT),
        ("FIELD_INTEGRITY_EXCEPTION", "OwnerId", "FIX-OWNER", FixKind.OWNER),
        ("INVALID_OR_NULL_FOR_RESTRICTED_PICKLIST", "Rating", "FIX-PICKLIST", FixKind.RECIPE),
        ("STRING_TOO_LONG", "Name", "FIX-LENGTH", FixKind.RECIPE),
        ("DUPLICATE_VALUE", "Legacy_Key__c", "FIX-DUPLICATE", FixKind.DUPLICATE),
        ("INSUFFICIENT_ACCESS_OR_READONLY", None, "FIX-ACCESS", FixKind.ACCESS),
        ("ENTITY_IS_DELETED", None, "FIX-DELETED", FixKind.DELETED),
        ("ALL_OR_NONE_OPERATION_ROLLED_BACK", None, "FIX-ROLLBACK", FixKind.RETRY),
        ("REQUEST_RUNNING_TOO_LONG", None, "FIX-TIMEOUT", FixKind.RETRY),
    ],
)
def test_each_known_code_gets_its_rule(
    code: str, field: str | None, rule_id: str, kind: FixKind
) -> None:
    rule = suggest(code, field, "Contact")
    assert rule is not None
    assert (rule.id, rule.kind) == (rule_id, kind)
    assert rule.text.split(".")[0] in rule.text


def test_the_parent_rule_names_the_object_and_its_parent() -> None:
    rule = suggest("REQUIRED_FIELD_MISSING", "AccountId", "Contact")
    assert rule is not None
    assert rule.text == (
        "Missing parent. Link each Contact to its Account with Match parent by on Map, or "
        "fill AccountId before you retry."
    )


def test_an_unknown_code_says_there_is_no_rule_and_never_guesses() -> None:
    assert suggest("UNKNOWN_EXCEPTION", None) is None
    _, groups = group_failures(_rec(_failed(1, "UNKNOWN_EXCEPTION")))
    assert groups[0].rule_id is None
    assert groups[0].kind is FixKind.NONE
    assert groups[0].suggestion == NO_RULE


# A large job


def test_100k_rows_with_20k_failures_in_five_codes_group_in_flat_memory() -> None:
    codes = (
        ("REQUIRED_FIELD_MISSING", ("AccountId",)),
        ("INVALID_EMAIL_ADDRESS", ("Email",)),
        ("UNABLE_TO_LOCK_ROW", ()),
        ("FIELD_CUSTOM_VALIDATION_EXCEPTION", ("Phone",)),
        ("STRING_TOO_LONG", ("Name",)),
    )
    errors = [RowError(code=code, fields=fields) for code, fields in codes]
    rows: list[RowResult] = []
    for row in range(1, 100_001):
        if row % 5 == 0:
            rows.append(
                RowResult.model_construct(
                    row=row, outcome=OUT.FAILED, errors=(errors[(row // 5) % 5],), ambiguous=False
                )
            )
        else:
            rows.append(
                RowResult.model_construct(
                    row=row,
                    outcome=OUT.COMMITTED,
                    record_id=SF_ID.format(row % 1000),
                    errors=(),
                    ambiguous=False,
                )
            )
    rec = Reconciliation.model_construct(rows=tuple(rows), unmatched=0)
    tracemalloc.start()
    try:
        failed_rows, groups = group_failures(rec, object_name="Contact")
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert failed_rows == 20_000
    assert [(g.rows, g.rule_id) for g in groups] == [
        (4_000, "FIX-AUTOMATION"),
        (4_000, "FIX-EMAIL"),
        (4_000, "FIX-PARENT"),
        (4_000, "FIX-LENGTH"),
        (4_000, "FIX-LOCK"),
    ]
    assert all(g.percent == 20 for g in groups)
    assert peak < 8 * 1024 * 1024


# The service


class Review(ReconcileSetup):
    def __init__(self, tmp_path: Path, *, on: bool = False) -> None:
        super().__init__(tmp_path)
        self.on = on
        self.summaries = FailureSummaries(
            self.files, self.workspaces, enabled=lambda: self.on, object_of=self.object_of
        )
        self.reconciler = ReconcileService(
            self.jobs,
            self.plans,
            self.workspaces,
            self.files,
            now=self.clock,
            on_reconciled=self.summaries.keep,
        )
        self.service = FailureReviewService(
            self.reconciler, self.jobs, self.plans, self.workspaces, object_of=self.object_of
        )

    @staticmethod
    def object_of(_workspace_id: str, _plan: ExecutionPlan, _client: str | None) -> str:
        return "Contact"

    def mixed(self) -> str:
        return self.collections_job(
            (committed(1), failed(2)), (failed(3), rolled_back(4)), (committed(5),)
        )


@pytest.fixture
def review(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Review]:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    made = Review(tmp_path)
    yield made
    made.close()


def test_the_service_reviews_an_ended_job_from_its_kept_results(review: Review) -> None:
    job_id = review.mixed()
    found = review.service.review(review.workspace.id, job_id, active_client=review.client.id)
    assert (found.job_id, found.object, found.operation) == (job_id, "Contact", Operation.INSERT)
    assert (found.rows, found.failed, found.parts) == (5, 3, 0)
    assert [(g.code, g.field, g.input_rows, g.rule_id) for g in found.groups] == [
        ("REQUIRED_FIELD_MISSING", "LastName", (2, 3), "FIX-REQUIRED"),
        ("ALL_OR_NONE_OPERATION_ROLLED_BACK", None, (4,), "FIX-ROLLBACK"),
    ]
    assert found.with_rule == 2


def test_a_running_job_or_one_with_no_failures_is_refused(review: Review) -> None:
    running = review.start(JobApi.REST_COLLECTIONS)
    with pytest.raises(FailureReviewNotEndedError):
        review.service.review(review.workspace.id, running, active_client=review.client.id)
    clean = review.collections_job(
        (committed(1), committed(2)), (committed(3), committed(4)), (committed(5),)
    )
    with pytest.raises(FailureReviewNothingError):
        review.service.review(review.workspace.id, clean, active_client=review.client.id)


def test_a_groups_retry_table_holds_only_that_groups_rows(review: Review) -> None:
    job_id = review.mixed()
    made = review.service.retry_group(
        review.workspace.id,
        job_id,
        "REQUIRED_FIELD_MISSING",
        "LastName",
        active_client=review.client.id,
    )
    assert made.selection.rows == (2, 3)
    assert made.table.row_count == 2


def test_a_load_sent_in_parts_is_reviewed_as_one_job(tmp_path: Path) -> None:
    split = Split(tmp_path)
    try:
        service = FailureReviewService(
            split.reconciler,
            split.jobs,
            split.plans,
            split.workspaces,
            object_of=lambda ws, plan, client: (
                split.sender.mapping_of(ws, plan, active_client=client).object
            ),
        )
        job = split.split_job()
        split.send(
            job,
            ACCOUNT,
            Sinks(collections=sinks().collections, bulk=SplitBulk(("failed", "failed"))),
        )
        target, upload = split.sender.rebuild_bulk(
            split.ws, job.header.id, split.describe_of, active_client=split.cid
        )
        found = service.review(
            split.ws, job.header.id, target=target, upload=upload, active_client=split.cid
        )
        assert (found.parts, found.failed, found.object) == (2, 2, "Account")
        assert [(g.code, g.field, g.input_rows) for g in found.groups] == [
            ("REQUIRED_FIELD_MISSING", "Phone", (1, 2))
        ]
        part = split.parts(job)[0]
        with pytest.raises(FailureReviewPartError):
            service.review(split.ws, part.header.id, active_client=split.cid)
    finally:
        split.close()


# Past-failure summaries


def test_with_the_setting_off_no_summary_is_kept(review: Review) -> None:
    review.mixed()
    review.reconciler.reconcile(review.workspace.id, review.mixed(), active_client=review.client.id)
    assert review.files.failure_summaries(review.workspace.folder) == []
    assert review.summaries.kept(review.client.id) == 0


def test_with_the_setting_on_a_summary_keeps_codes_fields_and_counts_only(review: Review) -> None:
    review.on = True
    job_id = review.mixed()
    review.reconciler.reconcile(review.workspace.id, job_id, active_client=review.client.id)
    kept = review.files.failure_summaries(review.workspace.folder)
    assert len(kept) == 1
    summary = kept[0]
    assert (summary.job_id, summary.object, summary.operation, summary.failed) == (
        job_id,
        "Contact",
        Operation.INSERT,
        3,
    )
    assert [(g.code, g.field, g.rows) for g in summary.groups] == [
        ("REQUIRED_FIELD_MISSING", "LastName", 2),
        ("ALL_OR_NONE_OPERATION_ROLLED_BACK", None, 1),
    ]
    assert set(summary.model_dump()) == {
        "job_id",
        "object",
        "operation",
        "environment",
        "finished_at",
        "failed",
        "groups",
    }
    # Reading the job again replaces its summary rather than adding one.
    review.reconciler.reconcile(review.workspace.id, job_id, active_client=review.client.id)
    assert review.summaries.kept(review.client.id) == 1


def test_the_next_scenario_for_the_object_warns_and_cites_the_job(review: Review) -> None:
    review.on = True
    job_id = review.mixed()
    review.reconciler.reconcile(review.workspace.id, job_id, active_client=review.client.id)
    past = review.summaries.for_workspace(review.workspace.id, active_client=review.client.id)
    scenario = parse_scenario(
        b'{"objects": [{"name": "Contact", "operation": "insert", "records": 5},'
        b' {"name": "Account", "operation": "insert", "records": 5}]}'
    )
    advice = AdvisorService().advise(scenario, past=past)
    warned = [line for line in advice.lines if line.text.startswith("Past failures:")]
    assert len(warned) == 1
    line = warned[0]
    assert (line.section, line.state) == (Section.WARNINGS, LineState.WARNING)
    assert f"job {short_job(job_id)}" in line.text
    assert "2 rows fail REQUIRED_FIELD_MISSING on LastName" in line.text
    assert line.sources[0].id == "ADV-05"
    other = parse_scenario(
        b'{"objects": [{"name": "Contact", "operation": "update", "records": 5}]}'
    )
    assert not [
        line for line in AdvisorService().advise(other, past=past).lines if "Past" in line.text
    ]


def test_turning_the_setting_off_hides_the_warnings_and_clear_removes_the_summaries(
    review: Review,
) -> None:
    review.on = True
    review.reconciler.reconcile(review.workspace.id, review.mixed(), active_client=review.client.id)
    review.on = False
    assert review.summaries.for_workspace(review.workspace.id, active_client=review.client.id) == ()
    assert review.summaries.kept(review.client.id) == 1
    assert review.summaries.clear(review.client.id) == 1
    assert review.summaries.kept(review.client.id) == 0


def test_the_warning_reads_like_the_board() -> None:
    summary = FailureSummary.model_validate(
        {
            "job_id": "job_7f3c21" + "0" * 26,
            "object": "Contact",
            "operation": "upsert",
            "environment": "UAT",
            "finished_at": datetime(2026, 12, 20, 16, 4, tzinfo=UTC),
            "failed": 1200,
            "groups": [
                {"code": "REQUIRED_FIELD_MISSING", "field": "AccountId", "rows": 650},
                {"code": "INVALID_EMAIL_ADDRESS", "field": "Email", "rows": 260},
            ],
        }
    )
    assert warning_text(summary) == (
        "the last Contact upsert into UAT (Dec 20, job 7f3c21) had 650 rows fail "
        "REQUIRED_FIELD_MISSING on AccountId and 260 rows fail INVALID_EMAIL_ADDRESS on Email."
    )
