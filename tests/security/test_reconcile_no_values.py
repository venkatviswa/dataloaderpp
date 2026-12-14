"""INT-040, ENC-06: reconciliation, error groups, retry selection, logs and error texts carry
row numbers, record IDs, codes and field names only; never a record value, even when a
Salesforce error message repeats one."""

import io
import logging
from collections.abc import Iterator
from pathlib import Path

import pytest

import tests.plan_setup as plan_setup
from dataloaderpp.core.bulk_ingest import IngestTarget, IngestUpload
from dataloaderpp.core.collections import RecordError, RecordOutcome, RecordStatus, result_csv
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.reconcile import (
    group_errors,
    parse_sf_error,
    reconcile_bulk,
    reconcile_collections,
    retry_rows,
)
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.infrastructure.workspace import STATE_FILE
from tests.unit.test_reconcile_service import FIVE, Setup

VALUES = ("Zelda Quartermaine", "zelda@example.invalid", "555-0199")
TARGET = IngestTarget.from_properties({"object": "Contact", "operation": "insert"})
ROW = f"{VALUES[0]},{VALUES[1]},{VALUES[2]}"
UPLOAD = IngestUpload(
    lineage=(1, 2), data=f"LastName,Email,Phone\n{ROW}\nAnn,a@x.invalid,1\n".encode()
)
FAILED = (
    '"sf__Id","sf__Error",LastName,Email,Phone\n'
    f'"","INVALID_EMAIL_ADDRESS:Email: invalid: {VALUES[1]}:{VALUES[0]} --",{ROW}\n'
).encode()


def _clean(text: str) -> None:
    for value in VALUES:
        assert value not in text


def test_bulk_reconciliation_and_groups_hold_no_values() -> None:
    rec = reconcile_bulk(TARGET, UPLOAD, None, FAILED, None)
    _clean(rec.model_dump_json())
    _clean(repr(group_errors(rec)))
    _clean(repr(retry_rows(rec)))


def test_a_message_that_repeats_a_value_gives_no_field() -> None:
    error = parse_sf_error(f"FIELD_CUSTOM_VALIDATION_EXCEPTION:bad {VALUES[2]}:{VALUES[1]} --")
    assert error is not None
    _clean(error.model_dump_json())


def test_collections_messages_are_never_carried() -> None:
    outcome = RecordOutcome(
        row=1,
        status=RecordStatus.FAILED,
        errors=(RecordError(status_code="X", fields=("Email",), message=VALUES[1]),),
    )
    rec = reconcile_collections((1,), None, result_csv([outcome]), None)
    _clean(rec.model_dump_json())


@pytest.mark.parametrize(
    "content",
    [
        f"row,status,record_id,created,error_codes,error_fields,error_messages\n{VALUES[0]},failed,,,,,\n",
        f"row,status,record_id,created,error_codes,error_fields,error_messages\n1,{VALUES[1]},,,,,\n",
        f"row,status,record_id,created,error_codes,error_fields,error_messages\n1,failed,,,{VALUES[2]},,\n",
        f'row,status,record_id,created,error_codes,error_fields,error_messages\n1,committed,"{VALUES[0]}",,,,\n',
    ],
    ids=["row", "status", "code", "record id"],
)
def test_refused_files_name_no_value(content: str) -> None:
    with pytest.raises(DataLoaderError) as refused:
        reconcile_collections((1,), None, content.encode(), None)
    _clean(str(refused.value))


def test_a_refused_bulk_file_names_no_value() -> None:
    success = f'"sf__Id","sf__Created",LastName,Email,Phone\n"{VALUES[0]}","true",{ROW}\n'
    with pytest.raises(DataLoaderError) as refused:
        reconcile_bulk(TARGET, UPLOAD, success.encode(), None, None)
    _clean(str(refused.value))


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Setup]:
    monkeypatch.setattr(
        plan_setup, "CSV", FIVE.replace(b"Cy,555-0102", f"{VALUES[0]},{VALUES[2]}".encode())
    )
    stream = io.StringIO()
    logger = logging.getLogger("test.reconcile.no_values")
    configure_logging(stream, Redactor(), logger=logger)
    made = Setup(tmp_path, logger)
    made.stream = stream  # type: ignore[attr-defined]
    yield made
    made.close()


def test_logs_and_state_hold_no_values(setup: Setup) -> None:
    from tests.unit.test_collections_run import committed, rolled_back

    bad = RecordOutcome(
        row=3,
        status=RecordStatus.FAILED,
        errors=(RecordError(status_code="X", fields=("Name",), message=VALUES[0]),),
    )
    job_id = setup.collections_job(
        (committed(1), committed(2)), (bad, rolled_back(4)), (committed(5),)
    )
    setup.reconciler.errors(setup.workspace.id, job_id, active_client=setup.client.id)
    setup.reconciler.create_retry(setup.workspace.id, job_id, active_client=setup.client.id)
    _clean(setup.stream.getvalue())  # type: ignore[attr-defined]
    state = (Path(setup.workspace.folder) / STATE_FILE).read_bytes()
    for value in VALUES:
        assert value.encode() not in state
