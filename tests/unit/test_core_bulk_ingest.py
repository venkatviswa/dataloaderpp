"""INT-038: Bulk 2.0 ingest contracts, upload checks, record counting and the polling
policy (§9.3, LDS-01, LDS-05, LDS-08). Synthetic only."""

import itertools
from pathlib import Path

import pytest

from dataloaderpp.core.bulk_ingest import (
    IngestInputError,
    IngestJob,
    IngestJobState,
    IngestNoAnswerError,
    IngestPolicy,
    IngestRefusedError,
    IngestTarget,
    IngestUpload,
    check_upload,
    count_records,
    ingest_delays,
)
from dataloaderpp.core.load_settings import ColumnDelimiter, LineEnding
from dataloaderpp.core.models import Operation

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "bulk_ingest"
JOB_ID = "7505g00000ABCDEAAA"
INSERT = {
    "object": "Contact",
    "operation": "insert",
    "contentType": "CSV",
    "columnDelimiter": "COMMA",
    "lineEnding": "LF",
}


def test_target_from_properties_round_trips() -> None:
    target = IngestTarget.from_properties(INSERT)
    assert target.operation is Operation.INSERT
    assert target.column_delimiter is ColumnDelimiter.COMMA
    assert target.properties() == INSERT
    upsert = INSERT | {"operation": "upsert", "externalIdFieldName": "Ext_Id__c"}
    assert IngestTarget.from_properties(upsert).properties() == upsert
    lead = INSERT | {
        "object": "Lead",
        "assignmentRuleId": "01Q5g000000ABCDEAA",
        "columnDelimiter": "PIPE",
        "lineEnding": "CRLF",
    }
    target = IngestTarget.from_properties(lead)
    assert (target.line_ending, target.assignment_rule_id) == (
        LineEnding.CRLF,
        "01Q5g000000ABCDEAA",
    )
    assert target.properties() == lead


def test_target_defaults_to_comma_and_lf() -> None:
    bare = {"object": "Contact", "operation": "insert"}
    assert IngestTarget.from_properties(bare).properties() == INSERT


@pytest.mark.parametrize(
    "properties",
    [
        INSERT | {"operation": "delete"},
        INSERT | {"operation": "hardDelete"},
        INSERT | {"operation": "upsert"},
        INSERT | {"externalIdFieldName": "Ext_Id__c"},
        INSERT | {"contentType": "JSON"},
        INSERT | {"columnDelimiter": "COLON"},
        INSERT | {"assignmentRuleId": "01Q5g000000ABCDEAA"},
        INSERT | {"object": "Contact\nX"},
        INSERT | {"concurrencyMode": "Serial"},
        {key: value for key, value in INSERT.items() if key != "object"},
    ],
)
def test_target_refuses_properties(properties: dict[str, str]) -> None:
    with pytest.raises(IngestInputError):
        IngestTarget.from_properties(properties)


def test_job_contract() -> None:
    job = IngestJob(id=JOB_ID, state=IngestJobState.JOB_COMPLETE, processed=5, failed=1)
    assert job.state.finished
    assert not IngestJobState.IN_PROGRESS.finished
    assert {s for s in IngestJobState if s.finished} == {
        IngestJobState.JOB_COMPLETE,
        IngestJobState.FAILED,
        IngestJobState.ABORTED,
    }
    with pytest.raises(ValueError, match="IngestJob"):
        IngestJob(id="001000000000001AAA", state=IngestJobState.OPEN)
    with pytest.raises(ValueError, match="IngestJob"):
        IngestJob(id=JOB_ID, state=IngestJobState.OPEN, processed=1, failed=2)


def test_upload_contract() -> None:
    assert IngestUpload(lineage=(1, 2), data=b"a\n1\n2\n").lineage == (1, 2)
    for lineage in [(), (1, 1), (0,)]:
        with pytest.raises(ValueError, match="IngestUpload"):
            IngestUpload(lineage=lineage, data=b"a\n1\n")
    with pytest.raises(ValueError, match="IngestUpload"):
        IngestUpload(lineage=(1,), data=b"")


def test_upload_size_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("dataloaderpp.core.bulk_ingest.MAX_UPLOAD_BYTES", 8)
    with pytest.raises(IngestInputError, match="larger"):
        check_upload(
            IngestTarget.from_properties(INSERT),
            IngestUpload(lineage=(1,), data=b"Name\nAnnabel\n"),
        )


def _upload(data: bytes, rows: int) -> IngestUpload:
    return IngestUpload(lineage=tuple(range(1, rows + 1)), data=data)


def test_upload_that_fits_passes() -> None:
    check_upload(
        IngestTarget.from_properties(INSERT), _upload(b'Name,Note\nAnn,"a\nb"\nBob,x\n', 2)
    )
    update = IngestTarget.from_properties(INSERT | {"operation": "update"})
    check_upload(update, _upload(b"ID,Name\n003000000000001AAA,Ann\n", 1))
    upsert = IngestTarget.from_properties(
        INSERT | {"operation": "upsert", "externalIdFieldName": "Ext_Id__c"}
    )
    check_upload(upsert, _upload(b"ext_id__c,Name\nE1,Ann\n", 1))
    pipe = IngestTarget.from_properties(INSERT | {"columnDelimiter": "PIPE", "lineEnding": "CRLF"})
    check_upload(pipe, _upload(b'Name|Note\r\nAnn|"a,b"\r\n', 1))


@pytest.mark.parametrize(
    ("properties", "data", "rows", "match"),
    [
        (INSERT, b"Name\nAnn\n", 2, "one record per row"),
        (INSERT, b"Name\nAnn\nBob\n", 1, "one record per row"),
        (INSERT, b"Id,Name\n003000000000001AAA,Ann\n", 1, "carries a record ID"),
        (INSERT | {"operation": "update"}, b"Name\nAnn\n", 1, "Id column"),
        (
            INSERT | {"operation": "upsert", "externalIdFieldName": "Ext_Id__c"},
            b"Name\nAnn\n",
            1,
            "external ID column",
        ),
        (INSERT | {"lineEnding": "CRLF"}, b"Name\nAnn\n", 1, "line ending"),
        (INSERT, b"Name\r\nAnn\r\n", 1, "line ending"),
        (INSERT, b"\xff\xfe", 1, "UTF-8"),
        (INSERT, b'Name,Note\nAnn,"open\n', 1, "CSV"),
    ],
)
def test_upload_that_does_not_fit_is_refused(
    properties: dict[str, str], data: bytes, rows: int, match: str
) -> None:
    with pytest.raises(IngestInputError, match=match):
        check_upload(IngestTarget.from_properties(properties), _upload(data, rows))


def test_count_records() -> None:
    target = IngestTarget.from_properties(INSERT)
    assert count_records((FIXTURES / "success.csv").read_bytes(), target) == 4
    assert count_records((FIXTURES / "failed.csv").read_bytes(), target) == 1
    assert count_records((FIXTURES / "unprocessed.csv").read_bytes(), target) == 0
    assert count_records(b"", target) == 0
    pipe = IngestTarget.from_properties(INSERT | {"columnDelimiter": "PIPE"})
    assert count_records(b'a|b\nx|"y\nz"\n', pipe) == 1
    with pytest.raises(IngestNoAnswerError):
        count_records(b"\xff\xfe", target)
    with pytest.raises(IngestNoAnswerError):
        count_records(b'a,b\nx,"open\n', target)


def test_policy_and_delays() -> None:
    policy = IngestPolicy(first_poll_seconds=1, max_poll_seconds=5)
    assert list(itertools.islice(ingest_delays(policy), 5)) == [1, 2, 4, 5, 5]
    with pytest.raises(ValueError, match="IngestPolicy"):
        IngestPolicy(first_poll_seconds=10, max_poll_seconds=5)


def test_refusal_text_names_only_status_and_code() -> None:
    error = IngestRefusedError(400, "INVALIDJOB")
    assert (
        error.message
        == "Salesforce refused the Bulk ingest request with HTTP 400 (error code INVALIDJOB)."
    )
