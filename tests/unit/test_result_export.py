"""INT-130: save an ended job's successes or failures as a CSV or Excel file (§11.3, LDS-06).

The successes file holds input row, Salesforce ID and created; the failures file holds
input row, the columns that were sent, error code and Salesforce's message, with rows that
were never processed as UNPROCESSED, in the order they were sent. Rows come from the job's
reconciliation, so a Bulk job's results are matched to rows by key.
"""

import csv
import io
import logging
import tracemalloc
from collections.abc import Iterator
from pathlib import Path

import openpyxl
import polars as pl
import pytest

import dataloaderpp.engines.result_export as engine
import tests.plan_setup as plan_setup
from dataloaderpp.application.jobs import ResultExport
from dataloaderpp.core.journal import JobApi
from dataloaderpp.core.reconcile import sf_error_text
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.result_export import (
    ResultCounts,
    ResultExportArchivedError,
    ResultExportEmptyError,
    ResultExportExistsError,
    ResultExportFolderError,
    ResultExportNoResultsError,
    ResultExportRunningError,
    ResultExportTooLargeError,
    ResultFileKind,
    ResultFormat,
    result_format_for,
)
from dataloaderpp.core.transforms import LINEAGE_NAME
from dataloaderpp.engines.result_export import failure_header, write_failures, write_successes
from dataloaderpp.engines.transforms import PAYLOAD_EXCLUDED_KEY
from tests.unit.test_collections_run import ID, committed, failed, rolled_back
from tests.unit.test_reconcile_service import BULK_TARGET, BULK_UPLOAD, FIVE, Setup

FAILURES = ResultFileKind.FAILURES
SUCCESSES = ResultFileKind.SUCCESSES
CSV = ResultFormat.CSV
XLSX = ResultFormat.XLSX


class ExportSetup(Setup):
    def __init__(self, tmp_path: Path, logger: logging.Logger | None = None) -> None:
        super().__init__(tmp_path, logger)
        self.exporter = ResultExport(self.reconciler, self.jobs, self.workspaces, logger=logger)
        self.out = tmp_path / "out"
        self.out.mkdir()

    def mixed(self) -> str:
        return self.collections_job(
            (committed(1), committed(2)), (failed(3), rolled_back(4)), (committed(5),)
        )

    def save(self, job_id: str, kind: ResultFileKind, name: str, **options: object) -> Path:
        target = self.out / name
        self.exporter.save(
            self.workspace.id,
            job_id,
            kind,
            target,
            options.pop("fmt", result_format_for(name) or CSV),  # type: ignore[arg-type]
            active_client=self.client.id,
            **options,  # type: ignore[arg-type]
        )
        return target

    def save_bulk(self, job_id: str, kind: ResultFileKind, name: str) -> Path:
        return self.save(job_id, kind, name, target=BULK_TARGET, upload=BULK_UPLOAD)


def rows_of(path: Path) -> list[list[str]]:
    if path.suffix == ".xlsx":
        book = openpyxl.load_workbook(path, read_only=True)
        sheet = book.active
        assert sheet is not None
        found = [
            ["" if v is None else str(v) for v in row] for row in sheet.iter_rows(values_only=True)
        ]
        width = len(found[0])
        found = [row + [""] * (width - len(row)) for row in found]
        book.close()
        return found
    return list(csv.reader(io.StringIO(path.read_text(encoding="utf-8"))))


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[ExportSetup]:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    made = ExportSetup(tmp_path)
    yield made
    made.close()


# What each file holds


def test_the_failures_file_holds_each_failed_row_with_what_was_sent(setup: ExportSetup) -> None:
    path = setup.save(setup.mixed(), FAILURES, "failures.csv")
    assert rows_of(path) == [
        ["Input row", "Name", "Phone", "Error code", "Error message"],
        ["3", "Cy", "555-0102", "REQUIRED_FIELD_MISSING", "synthetic message"],
        ["4", "Di", "555-0103", "ALL_OR_NONE_OPERATION_ROLLED_BACK", ""],
    ]


def test_the_successes_file_holds_each_row_with_its_salesforce_id(setup: ExportSetup) -> None:
    path = setup.save(setup.mixed(), SUCCESSES, "successes.csv")
    found = rows_of(path)
    assert found[0] == ["Input row", "Salesforce ID", "Created"]
    assert [row[:2] for row in found[1:]] == [
        ["1", ID.format(1)],
        ["2", ID.format(2)],
        ["5", ID.format(5)],
    ]


def test_a_bulk_jobs_failures_are_matched_by_key_and_unprocessed_rows_named(
    setup: ExportSetup,
) -> None:
    path = setup.save_bulk(setup.bulk_job(), FAILURES, "failures.csv")
    assert rows_of(path) == [
        ["Input row", "Name", "Phone", "Error code", "Error message"],
        ["3", "Cy", "555-0102", "UNPROCESSED", "Not processed"],
        ["4", "Di", "555-0103", "REQUIRED_FIELD_MISSING", "Required fields are missing: [Phone]"],
    ]


def test_a_bulk_jobs_successes_say_whether_each_record_was_created(setup: ExportSetup) -> None:
    path = setup.save_bulk(setup.bulk_job(), SUCCESSES, "successes.csv")
    assert rows_of(path)[1:] == [
        ["1", "003000000000001AAA", "true"],
        ["2", "003000000000002AAA", "true"],
        ["5", "003000000000005AAA", "true"],
    ]


def test_an_excel_workbook_holds_the_same_rows(setup: ExportSetup) -> None:
    job_id = setup.mixed()
    assert rows_of(setup.save(job_id, FAILURES, "f.xlsx")) == rows_of(
        setup.save(job_id, FAILURES, "f.csv")
    )
    assert rows_of(setup.save(job_id, SUCCESSES, "s.xlsx"))[1][:2] == ["1", ID.format(1)]


def test_the_counts_say_how_many_rows_each_file_holds(setup: ExportSetup) -> None:
    counts = setup.exporter.counts(setup.workspace.id, setup.mixed(), active_client=setup.client.id)
    assert counts == ResultCounts(successes=3, failures=2, unknown=0)


def test_the_saved_result_says_the_rows_written(setup: ExportSetup) -> None:
    saved = setup.exporter.save(
        setup.workspace.id,
        setup.mixed(),
        FAILURES,
        setup.out / "f.csv",
        CSV,
        active_client=setup.client.id,
    )
    assert (saved.kind, saved.format, saved.rows, saved.unknown) == (FAILURES, CSV, 2, 0)


# What is refused


def test_a_job_that_has_not_finished_is_refused(setup: ExportSetup) -> None:
    job_id = setup.start(JobApi.REST_COLLECTIONS)
    with pytest.raises(ResultExportRunningError, match="once the job finishes"):
        setup.save(job_id, FAILURES, "f.csv")


def test_a_job_in_an_archived_workspace_is_refused(setup: ExportSetup) -> None:
    job_id = setup.mixed()
    setup.workspaces.archive(setup.workspace.id, active_client=setup.client.id)
    with pytest.raises(ResultExportArchivedError, match="Reopen the workspace"):
        setup.save(job_id, FAILURES, "f.csv")


def test_a_job_with_no_results_on_this_computer_is_refused(setup: ExportSetup) -> None:
    # Submitted, then the answer was lost: the job ended Unknown and keeps no result file.
    job_id = setup.start(JobApi.BULK_INGEST)
    setup.jobs.begin_submit(setup.workspace.id, job_id, active_client=setup.client.id)
    setup.jobs.response_lost(setup.workspace.id, job_id, active_client=setup.client.id)
    with pytest.raises(ResultExportNoResultsError, match="aren't on this computer"):
        setup.save_bulk(job_id, FAILURES, "f.csv")


def test_an_existing_file_is_kept_unless_replacing_is_asked_for(setup: ExportSetup) -> None:
    job_id = setup.mixed()
    target = setup.out / "successes.csv"
    target.write_text("keep me\n", encoding="utf-8")
    with pytest.raises(ResultExportExistsError, match=r"successes\.csv already exists"):
        setup.save(job_id, SUCCESSES, "successes.csv")
    assert target.read_text(encoding="utf-8") == "keep me\n"
    setup.save(job_id, SUCCESSES, "successes.csv", overwrite=True)
    assert rows_of(target)[0] == ["Input row", "Salesforce ID", "Created"]


def test_a_missing_folder_is_refused(setup: ExportSetup) -> None:
    with pytest.raises(ResultExportFolderError):
        setup.save(setup.mixed(), FAILURES, "missing/f.csv")


def test_a_file_too_long_for_excel_is_refused_as_xlsx_but_saved_as_csv(
    setup: ExportSetup, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(engine, "EXCEL_ROW_LIMIT", 1)
    job_id = setup.mixed()
    with pytest.raises(ResultExportTooLargeError, match="Save it as CSV"):
        setup.save(job_id, FAILURES, "f.xlsx")
    assert not (setup.out / "f.xlsx").exists()
    assert len(rows_of(setup.save(job_id, FAILURES, "f.csv"))) == 3


def test_failures_are_refused_when_every_row_went_in(setup: ExportSetup) -> None:
    job_id = setup.collections_job(
        (committed(1), committed(2)), (committed(3), committed(4)), (committed(5),)
    )
    with pytest.raises(ResultExportEmptyError, match="Every row went in"):
        setup.save(job_id, FAILURES, "f.csv")
    assert not (setup.out / "f.csv").exists()


# Privacy


def test_the_log_holds_counts_never_a_value_or_the_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    stream = io.StringIO()
    logger = logging.getLogger("tests.result_export")
    configure_logging(stream, Redactor(), logger=logger)
    made = ExportSetup(tmp_path, logger)
    try:
        made.save(made.mixed(), FAILURES, "acme-failures.csv")
    finally:
        made.close()
    text = stream.getvalue()
    assert "results.saved" in text
    for secret in ("Cy", "555-0102", "synthetic message", "acme-failures"):
        assert secret not in text


# The engine


def test_columns_left_out_of_the_payload_are_left_out_of_the_failures_file(tmp_path: Path) -> None:
    table = tmp_path / "t.parquet"
    pl.DataFrame({LINEAGE_NAME: [1, 2], "Name": ["A", "B"], "Note": ["x", "y"]}).write_parquet(
        table, metadata={PAYLOAD_EXCLUDED_KEY: '["Note"]'}
    )
    target = tmp_path / "f.csv"
    assert write_failures(table, [(2, "C", "m")], target, CSV) == 1
    assert rows_of(target) == [
        ["Input row", "Name", "Error code", "Error message"],
        ["2", "B", "C", "m"],
    ]


def test_date_times_are_written_as_they_were_sent(tmp_path: Path) -> None:
    """Review, Dec 22: a naive date-time is the source's local time, which the send
    converts from the plan's source time zone. Written with a ``Z`` it would read as UTC
    when the fixed file is loaded again, hours off. It is written without a zone, as the
    send's own text form writes it; a zoned one is written in UTC with ``Z``."""
    from datetime import UTC, datetime

    table = tmp_path / "t.parquet"
    pl.DataFrame(
        {
            LINEAGE_NAME: [1],
            "Local": [datetime(2026, 3, 2, 9, 0)],  # noqa: DTZ001 - a naive value on purpose
            "Zoned": [datetime(2026, 3, 2, 14, 0, tzinfo=UTC)],
        }
    ).write_parquet(table)
    target = tmp_path / "f.csv"
    write_failures(table, [(1, "C", "m")], target, CSV)
    assert rows_of(target)[1] == [
        "1",
        "2026-03-02T09:00:00.000",
        "2026-03-02T14:00:00.000Z",
        "C",
        "m",
    ]


def test_a_sent_column_named_like_the_apps_own_is_marked_as_sent() -> None:
    assert failure_header(["Error code", "Name"]) == (
        "Input row",
        "Error code (sent)",
        "Name",
        "Error code",
        "Error message",
    )


def test_a_value_that_looks_like_a_formula_stays_text_in_excel(tmp_path: Path) -> None:
    table = tmp_path / "t.parquet"
    pl.DataFrame({LINEAGE_NAME: [1], "Name": ['=HYPERLINK("x")']}).write_parquet(table)
    target = tmp_path / "f.xlsx"
    write_failures(table, [(1, "C", "m")], target, XLSX)
    sheet = openpyxl.load_workbook(target).active
    assert sheet is not None
    assert (sheet["B2"].value, sheet["B2"].data_type) == ('=HYPERLINK("x")', "s")


def test_successes_are_written_in_input_row_order(tmp_path: Path) -> None:
    target = tmp_path / "s.csv"
    write_successes([(4, "003SYNTH4", False), (2, "003SYNTH2", None)], target, CSV)
    assert rows_of(target)[1:] == [["2", "003SYNTH2", ""], ["4", "003SYNTH4", "false"]]


def test_a_failed_write_leaves_no_partial_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: object, **__: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(engine.csv, "writer", broken)
    with pytest.raises(OSError, match="disk full"):
        write_successes([(1, "003SYNTH1", True)], tmp_path / "s.csv", CSV)
    assert list(tmp_path.iterdir()) == []


def test_the_suffix_names_the_format() -> None:
    assert result_format_for("a.CSV") is CSV
    assert result_format_for("a.xlsx") is XLSX
    assert result_format_for("a.parquet") is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "REQUIRED_FIELD_MISSING:Required fields are missing: [Phone]:Phone --",
            "Required fields are missing: [Phone]",
        ),
        ("DUPLICATE_VALUE:duplicate value found: Email", "duplicate value found: Email"),
        ("no code here", "no code here"),
    ],
)
def test_salesforces_message_is_kept_without_its_code_and_field_list(
    text: str, expected: str
) -> None:
    assert sf_error_text(text) == expected


# Memory


def _wide_table(path: Path, rows: int, columns: int) -> None:
    frame = pl.DataFrame({LINEAGE_NAME: range(1, rows + 1)}).with_columns(
        [
            pl.format("v{}-{}", pl.col(LINEAGE_NAME), pl.lit(n)).alias(f"C{n}")
            for n in range(columns)
        ]
    )
    frame.write_parquet(path, row_group_size=10_000)


def test_a_100k_by_300_failures_file_is_written_with_flat_memory(tmp_path: Path) -> None:
    table = tmp_path / "wide.parquet"
    _wide_table(table, 100_000, 300)
    errors = [(row, "FIELD_INTEGRITY_EXCEPTION", "synthetic message") for row in range(1, 100_001)]
    target = tmp_path / "f.csv"
    tracemalloc.start()
    try:
        written = write_failures(table, errors, target, CSV)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert written == 100_000
    assert peak < 50 * 1024 * 1024
    with target.open(encoding="utf-8") as handle:
        header = next(csv.reader(handle))
    assert len(header) == 303


def test_a_workbook_is_written_in_batches_with_flat_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(engine, "BATCH_CELLS", 10_000)  # 434 rows a batch: 12 batches
    table = tmp_path / "wide.parquet"
    _wide_table(table, 5_000, 20)
    errors = [(row, "FIELD_INTEGRITY_EXCEPTION", "synthetic message") for row in range(1, 5_001)]
    target = tmp_path / "f.xlsx"
    tracemalloc.start()
    try:
        written = write_failures(table, errors, target, XLSX)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert written == 5_000
    assert peak < 20 * 1024 * 1024
    assert rows_of(target)[-1][0] == "5000"


def test_every_refusal_exits_as_refused() -> None:
    from dataloaderpp.cli.exit_codes import EXIT_FOR_ERROR, ExitCode
    from dataloaderpp.core import result_export

    refusals = [
        error
        for name in result_export.__all__
        if isinstance(error := getattr(result_export, name), type)
        and issubclass(error, result_export.ResultExportError)
        and error is not result_export.ResultExportError
    ]
    assert len(refusals) == 7
    assert all(EXIT_FOR_ERROR[error.code] is ExitCode.REFUSED for error in refusals)


def test_an_80k_success_20k_failure_bulk_job_saves_both_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from dataloaderpp.application.jobs import BulkIngestRun
    from dataloaderpp.core.bulk_ingest import IngestJob, IngestJobState, IngestUpload
    from dataloaderpp.core.journal import ResultKind
    from tests.unit.test_bulk_ingest_run import POLICY, REMOTE, Waits
    from tests.unit.test_bulk_ingest_run import FakeSink as BulkSink

    total = 100_000
    numbers = range(1, total + 1)
    monkeypatch.setattr(
        plan_setup,
        "CSV",
        b"Name,Phone\n" + b"".join(f"P{n},555-{n:06d}\n".encode() for n in numbers),
    )
    upload = IngestUpload(
        lineage=tuple(numbers),
        data=b"LastName,Email\n" + b"".join(f"N{n},n{n}@x.invalid\n".encode() for n in numbers),
    )
    failing = {n for n in numbers if n % 5 == 0}  # 20,000 rows
    success = b'"sf__Id","sf__Created",LastName,Email\n' + b"".join(
        f'"003{n:012d}AAA","true",N{n},n{n}@x.invalid\n'.encode()
        for n in reversed(numbers)
        if n not in failing
    )
    failed = b'"sf__Id","sf__Error",LastName,Email\n' + b"".join(
        f'"","FIELD_INTEGRITY_EXCEPTION:Synthetic reason:Email --",N{n},n{n}@x.invalid\n'.encode()
        for n in sorted(failing)
    )
    made = ExportSetup(tmp_path)
    try:
        job_id = made.start(JobApi.BULK_INGEST)
        sink = BulkSink(
            status=[
                IngestJob(
                    id=REMOTE, state=IngestJobState.JOB_COMPLETE, processed=total, failed=20_000
                )
            ],
            results={
                ResultKind.SUCCESS: [success],
                ResultKind.FAILURE: [failed],
                ResultKind.UNPROCESSED: [b"LastName,Email\n"],
            },
        )
        waits = Waits()
        BulkIngestRun(
            made.jobs, made.plans, sink, policy=POLICY, sleep=waits.sleep, clock=waits.clock
        ).run(made.workspace.id, job_id, BULK_TARGET, upload, active_client=made.client.id)
        options = {"target": BULK_TARGET, "upload": upload}
        assert made.exporter.counts(
            made.workspace.id, job_id, active_client=made.client.id, **options
        ) == ResultCounts(successes=80_000, failures=20_000, unknown=0)
        succeeded = rows_of(made.save(job_id, SUCCESSES, "s.csv", **options))
        failures = rows_of(made.save(job_id, FAILURES, "f.csv", **options))
    finally:
        made.close()
    assert len(succeeded) - 1 == 80_000
    assert len(failures) - 1 == 20_000
    rows = [int(row[0]) for row in succeeded[1:]] + [int(row[0]) for row in failures[1:]]
    assert sorted(rows) == list(numbers)
    assert succeeded[1] == ["1", "003000000000001AAA", "true"]
    assert failures[1] == ["5", "P5", "555-000005", "FIELD_INTEGRITY_EXCEPTION", "Synthetic reason"]
