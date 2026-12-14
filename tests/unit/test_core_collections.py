"""INT-037: Collections contracts, the 200-record limit and the result file layout (§9.3,
LDS-02, LDS-05). Synthetic only."""

import csv
import io

import pytest

from dataloaderpp.core.collections import (
    RESULT_COLUMNS,
    BatchOutcome,
    CollectionsRefusedError,
    CollectionsRequest,
    CollectionsTarget,
    RecordError,
    RecordOutcome,
    RecordStatus,
    clean_text,
    result_csv,
    unprocessed_csv,
)
from dataloaderpp.core.load_settings import Assignment, LoadSettings
from dataloaderpp.core.models import Operation

ID1 = "003000000000001AAA"


def _target(**changes: object) -> CollectionsTarget:
    data: dict[str, object] = {
        "object": "Contact",
        "operation": Operation.INSERT,
        "all_or_none": False,
    }
    return CollectionsTarget.model_validate(data | changes)


def test_target_for_each_write() -> None:
    assert _target().operation is Operation.INSERT
    assert _target(operation=Operation.UPDATE).external_id_field is None
    upsert = _target(operation=Operation.UPSERT, external_id_field="Ext_Id__c")
    assert upsert.external_id_field == "Ext_Id__c"


@pytest.mark.parametrize(
    "changes",
    [
        {"operation": Operation.DELETE},
        {"operation": Operation.UPSERT},
        {"operation": Operation.INSERT, "external_id_field": "Ext_Id__c"},
        {"object": "Contact; DROP"},
        {"headers": (("Authorization", "Bearer x"),)},
        {"headers": (("Sforce-Auto-Assign", "FALSE\r\nX: y"),)},
        {"headers": (("Sforce-Auto-Assign", "FALSE"), ("Sforce-Auto-Assign", "TRUE"))},
        {"all_or_none": None},
    ],
)
def test_target_refuses(changes: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="CollectionsTarget"):
        _target(**changes)


def test_target_from_settings_carries_all_or_none_and_headers() -> None:
    settings = LoadSettings(all_or_none=True, assignment=Assignment.ACTIVE, duplicate_header=True)
    target = CollectionsTarget.from_settings("Account", Operation.UPDATE, None, settings)
    assert target.all_or_none is True
    assert dict(target.headers) == {
        "Sforce-Auto-Assign": "TRUE",
        "Sforce-Duplicate-Rule-Header": (
            "allowSave=false; includeRecordDetails=false; runAsCurrentUser=false"
        ),
    }


def test_request_holds_one_to_two_hundred_unique_rows() -> None:
    assert CollectionsRequest(lineage=tuple(range(1, 201)), body=b"{}").lineage[-1] == 200
    for lineage in [(), tuple(range(1, 202)), (1, 1), (0,)]:
        with pytest.raises(ValueError, match="CollectionsRequest"):
            CollectionsRequest(lineage=lineage, body=b"{}")
    with pytest.raises(ValueError, match="CollectionsRequest"):
        CollectionsRequest(lineage=(1,), body=b"")


def test_outcome_rules() -> None:
    problem = RecordError(status_code="REQUIRED_FIELD_MISSING", fields=("LastName",))
    assert RecordOutcome(row=1, status=RecordStatus.COMMITTED, record_id=ID1).errors == ()
    assert RecordOutcome(row=2, status=RecordStatus.FAILED, errors=(problem,)).record_id is None
    with pytest.raises(ValueError, match="RecordOutcome"):
        RecordOutcome(row=1, status=RecordStatus.COMMITTED)
    with pytest.raises(ValueError, match="RecordOutcome"):
        RecordOutcome(row=1, status=RecordStatus.COMMITTED, record_id=ID1, errors=(problem,))
    with pytest.raises(ValueError, match="RecordOutcome"):
        RecordOutcome(row=1, status=RecordStatus.ROLLED_BACK)
    with pytest.raises(ValueError, match="RecordOutcome"):
        RecordOutcome(row=1, status=RecordStatus.COMMITTED, record_id="not-an-id")
    with pytest.raises(ValueError, match="RecordError"):
        RecordError(status_code="lower case")


def test_batch_counts() -> None:
    problem = RecordError(status_code="X")
    batch = BatchOutcome(
        outcomes=(
            RecordOutcome(row=1, status=RecordStatus.COMMITTED, record_id=ID1),
            RecordOutcome(row=2, status=RecordStatus.FAILED, errors=(problem,)),
            RecordOutcome(row=3, status=RecordStatus.ROLLED_BACK, errors=(problem,)),
        )
    )
    assert [batch.count(status) for status in RecordStatus] == [1, 1, 1]
    with pytest.raises(ValueError, match="BatchOutcome"):
        BatchOutcome(outcomes=())


def _rows(content: bytes) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(content.decode("utf-8"))))


def test_result_file_layout() -> None:
    outcomes = [
        RecordOutcome(row=4, status=RecordStatus.COMMITTED, record_id=ID1, created=True),
        RecordOutcome(
            row=7,
            status=RecordStatus.FAILED,
            errors=(
                RecordError(status_code="A_CODE", fields=("Name", "Phone"), message="first"),
                RecordError(status_code="B_CODE", message="second, with a comma"),
            ),
        ),
    ]
    content = result_csv(outcomes)
    assert content.split(b"\n", 1)[0].decode() == ",".join(RESULT_COLUMNS)
    first, second = _rows(content)
    assert first == {
        "row": "4",
        "status": "committed",
        "record_id": ID1,
        "created": "true",
        "error_codes": "",
        "error_fields": "",
        "error_messages": "",
    }
    assert second["status"] == "failed"
    assert second["error_codes"] == "A_CODE;B_CODE"
    assert second["error_fields"] == "Name,Phone;"
    assert second["error_messages"] == "first | second, with a comma"
    assert b"\r\n" not in content


def test_unprocessed_file_layout() -> None:
    rows = _rows(unprocessed_csv([5, 6]))
    assert [(row["row"], row["status"], row["record_id"]) for row in rows] == [
        ("5", "unprocessed", ""),
        ("6", "unprocessed", ""),
    ]
    assert _rows(unprocessed_csv([])) == []


def test_clean_text_removes_control_characters_and_cuts() -> None:
    assert clean_text("a\nb\x00c\x7f", 10) == "a b c "
    assert clean_text("x" * 50, 5) == "xxxxx"


def test_refusal_text_names_only_status_and_code() -> None:
    error = CollectionsRefusedError(400, "INVALID_FIELD")
    assert (
        error.message
        == "Salesforce refused the write request with HTTP 400 (error code INVALID_FIELD)."
    )
    assert CollectionsRefusedError(404, None).message.endswith("HTTP 404.")
