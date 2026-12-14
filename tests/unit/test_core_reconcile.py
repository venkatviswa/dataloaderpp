"""INT-040: reconciliation gives one outcome per planned row from a job's result files,
matching Bulk results by key and never by order (§11.3); errors are grouped by field and
code; a retry selects only rows that are certainly not saved (T-09)."""

import pytest

from dataloaderpp.core.bulk_ingest import IngestTarget, IngestUpload
from dataloaderpp.core.collections import (
    RecordError,
    RecordOutcome,
    RecordStatus,
    result_csv,
    unprocessed_csv,
)
from dataloaderpp.core.reconcile import (
    MAX_FIRST_ROWS,
    ErrorGroup,
    HoldReason,
    ReconcileFileError,
    ReconcileInputError,
    Reconciliation,
    RowError,
    RowOutcome,
    RowResult,
    group_errors,
    parse_sf_error,
    reconcile_bulk,
    reconcile_collections,
    retry_rows,
)

OUT = RowOutcome
ID = "003000000000{:03d}AAA"


def _target(operation: str = "insert", **extra: str) -> IngestTarget:
    return IngestTarget.from_properties({"object": "Contact", "operation": operation} | extra)


def committed(row: int) -> RecordOutcome:
    return RecordOutcome(row=row, status=RecordStatus.COMMITTED, record_id=ID.format(row))


def failed(row: int, *errors: tuple[str, tuple[str, ...]]) -> RecordOutcome:
    made = errors or (("REQUIRED_FIELD_MISSING", ("LastName",)),)
    return RecordOutcome(
        row=row,
        status=RecordStatus.FAILED,
        errors=tuple(RecordError(status_code=c, fields=f, message="m") for c, f in made),
    )


def rolled_back(row: int) -> RecordOutcome:
    return RecordOutcome(
        row=row,
        status=RecordStatus.ROLLED_BACK,
        errors=(RecordError(status_code="ALL_OR_NONE_OPERATION_ROLLED_BACK"),),
    )


def _by_row(rec: Reconciliation) -> dict[int, RowResult]:
    return {result.row: result for result in rec.rows}


# Contracts


def test_a_committed_row_carries_its_record_id() -> None:
    with pytest.raises(ValueError, match="RowResult"):
        RowResult(row=1, outcome=OUT.COMMITTED)


def test_only_an_unknown_row_can_be_ambiguous() -> None:
    with pytest.raises(ValueError, match="RowResult"):
        RowResult(row=1, outcome=OUT.FAILED, ambiguous=True)
    assert RowResult(row=1, outcome=OUT.UNKNOWN, ambiguous=True).ambiguous


def test_a_row_without_errors_is_not_failed() -> None:
    with pytest.raises(ValueError, match="RowResult"):
        RowResult(
            row=1, outcome=OUT.COMMITTED, record_id=ID.format(1), errors=(RowError(code="X"),)
        )


def test_row_errors_hold_codes_and_api_names_only() -> None:
    with pytest.raises(ValueError, match="RowError"):
        RowError(code="not a code")
    with pytest.raises(ValueError, match="RowError"):
        RowError(code="X", fields=("bad value!",))


def test_a_reconciliation_has_every_row_once() -> None:
    one = RowResult(row=1, outcome=OUT.UNKNOWN)
    with pytest.raises(ValueError, match="Reconciliation"):
        Reconciliation(rows=(one, one))
    with pytest.raises(ValueError, match="Reconciliation"):
        Reconciliation(rows=())


def test_counts_cover_every_outcome() -> None:
    rec = Reconciliation(
        rows=(
            RowResult(row=1, outcome=OUT.COMMITTED, record_id=ID.format(1)),
            RowResult(row=2, outcome=OUT.UNKNOWN),
            RowResult(row=3, outcome=OUT.UNKNOWN, ambiguous=True),
        ),
        unmatched=2,
    )
    assert rec.count(OUT.COMMITTED) == 1
    assert rec.count(OUT.UNKNOWN) == 2
    assert rec.count(OUT.FAILED) == 0
    assert rec.ambiguous == 1
    assert rec.unmatched == 2


# Collections


def test_collections_files_give_one_outcome_per_row() -> None:
    rec = reconcile_collections(
        (1, 2, 3, 4, 5, 6),
        result_csv([committed(1), committed(2)]),
        result_csv([failed(3), rolled_back(4)]),
        unprocessed_csv([5]),
    )
    rows = _by_row(rec)
    assert [rows[n].outcome for n in range(1, 7)] == [
        OUT.COMMITTED,
        OUT.COMMITTED,
        OUT.FAILED,
        OUT.ROLLED_BACK,
        OUT.UNPROCESSED,
        OUT.UNKNOWN,
    ]
    assert rows[1].record_id == ID.format(1)
    assert rows[3].errors == (RowError(code="REQUIRED_FIELD_MISSING", fields=("LastName",)),)
    assert rows[4].errors == (RowError(code="ALL_OR_NONE_OPERATION_ROLLED_BACK"),)
    assert rec.unmatched == 0


def test_collections_errors_keep_their_own_fields() -> None:
    rec = reconcile_collections(
        (1,),
        None,
        result_csv([failed(1, ("A_CODE", ("F1", "F2")), ("B_CODE", ()))]),
        None,
    )
    assert rec.rows[0].errors == (
        RowError(code="A_CODE", fields=("F1", "F2")),
        RowError(code="B_CODE"),
    )


def test_a_collections_row_not_planned_is_counted_not_assigned() -> None:
    rec = reconcile_collections((1,), result_csv([committed(1), committed(9)]), None, None)
    assert len(rec.rows) == 1
    assert rec.unmatched == 1


def test_a_collections_row_answered_twice_is_unknown() -> None:
    rec = reconcile_collections((1,), result_csv([committed(1)]), result_csv([failed(1)]), None)
    assert rec.rows[0].outcome is OUT.UNKNOWN
    assert rec.rows[0].ambiguous


def test_no_files_leaves_every_row_unknown() -> None:
    rec = reconcile_collections((1, 2), None, None, None)
    assert [r.outcome for r in rec.rows] == [OUT.UNKNOWN, OUT.UNKNOWN]


@pytest.mark.parametrize(
    "content",
    [
        b"\xff\xfe",
        b"row,status\n1,committed\n",
        b"row,status,record_id,created,error_codes,error_fields,error_messages\nx,failed,,,,,\n",
        b"row,status,record_id,created,error_codes,error_fields,error_messages\n1,saved,,,,,\n",
        b'row,status,record_id,created,error_codes,error_fields,error_messages\n1,"fail\n',
        b"row,status,record_id,created,error_codes,error_fields,error_messages\n1,failed\n",
        b"row,status,record_id,created,error_codes,error_fields,error_messages\n1,committed,,,,,\n",
    ],
    ids=[
        "not utf-8",
        "wrong header",
        "row not a number",
        "unknown status",
        "broken quote",
        "too few values",
        "saved without id",
    ],
)
def test_an_unreadable_collections_file_is_refused(content: bytes) -> None:
    with pytest.raises(ReconcileFileError):
        reconcile_collections((1,), content, None, None)


@pytest.mark.parametrize("rows", [(), (1, 1), (0,)], ids=["none", "twice", "zero"])
def test_planned_rows_are_unique_and_positive(rows: tuple[int, ...]) -> None:
    with pytest.raises(ReconcileInputError):
        reconcile_collections(rows, None, None, None)


# Bulk: matching by key, never by order


INSERT_DATA = b"LastName,Email\nAnn,a@x.invalid\nBob,b@x.invalid\nCy,c@x.invalid\n"
INSERT = IngestUpload(lineage=(10, 11, 12), data=INSERT_DATA)


def test_bulk_insert_matches_whole_rows_in_any_order() -> None:
    success = (
        b'"sf__Id","sf__Created",LastName,Email\n'
        b'"003000000000012AAA","true",Cy,c@x.invalid\n'
        b'"003000000000010AAA","true",Ann,a@x.invalid\n'
    )
    failure = (
        b'"sf__Id","sf__Error",LastName,Email\n'
        b'"","INVALID_EMAIL_ADDRESS:Email: invalid email address: b@x.invalid:Email --",'
        b"Bob,b@x.invalid\n"
    )
    rec = reconcile_bulk(_target(), INSERT, success, failure, b"LastName,Email\n")
    rows = _by_row(rec)
    assert rows[10].outcome is OUT.COMMITTED
    assert rows[10].record_id == "003000000000010AAA"
    assert rows[12].record_id == "003000000000012AAA"
    assert rows[11].outcome is OUT.FAILED
    assert rows[11].errors == (RowError(code="INVALID_EMAIL_ADDRESS", fields=("Email",)),)
    assert rec.unmatched == 0


def test_bulk_headers_match_without_case() -> None:
    success = (
        b'"sf__Id","sf__Created",lastname,EMAIL\n"003000000000010AAA","true",Ann,a@x.invalid\n'
    )
    rec = reconcile_bulk(_target(), INSERT, success, None, None)
    assert _by_row(rec)[10].outcome is OUT.COMMITTED


def test_identical_insert_rows_are_ambiguous_and_unknown() -> None:
    data = b"LastName\nAnn\nAnn\nBob\n"
    upload = IngestUpload(lineage=(1, 2, 3), data=data)
    success = b'"sf__Id","sf__Created",LastName\n"003000000000001AAA","true",Ann\n'
    rec = reconcile_bulk(_target(), upload, success, None, None)
    rows = _by_row(rec)
    assert (rows[1].outcome, rows[1].ambiguous) == (OUT.UNKNOWN, True)
    assert (rows[2].outcome, rows[2].ambiguous) == (OUT.UNKNOWN, True)
    assert (rows[3].outcome, rows[3].ambiguous) == (OUT.UNKNOWN, False)
    assert rec.unmatched == 0


def test_a_bulk_result_row_with_no_input_row_is_counted() -> None:
    success = (
        b'"sf__Id","sf__Created",LastName,Email\n"003000000000099AAA","true",Zed,z@x.invalid\n'
    )
    rec = reconcile_bulk(_target(), INSERT, success, None, None)
    assert rec.unmatched == 1
    assert all(r.outcome is OUT.UNKNOWN for r in rec.rows)


def test_a_row_answered_twice_by_bulk_is_unknown() -> None:
    success = (
        b'"sf__Id","sf__Created",LastName,Email\n'
        b'"003000000000010AAA","true",Ann,a@x.invalid\n'
        b'"003000000000011AAA","true",Ann,a@x.invalid\n'
    )
    rec = reconcile_bulk(_target(), INSERT, success, None, None)
    assert (_by_row(rec)[10].outcome, _by_row(rec)[10].ambiguous) == (OUT.UNKNOWN, True)


def test_bulk_update_matches_on_the_first_15_characters_of_the_id() -> None:
    data = b"Id,Phone\n003000000000001AAA,1\n003000000000002,2\n"
    upload = IngestUpload(lineage=(1, 2), data=data)
    success = (
        b'"sf__Id","sf__Created",Id,Phone\n"003000000000002AAA","false",003000000000002AAA,2\n'
    )
    failure = (
        b'"sf__Id","sf__Error",Id,Phone\n'
        b'"","ENTITY_IS_DELETED:entity is deleted:--",003000000000001,1\n'
    )
    rows = _by_row(reconcile_bulk(_target("update"), upload, success, failure, None))
    assert rows[2].outcome is OUT.COMMITTED
    assert rows[1].outcome is OUT.FAILED
    assert rows[1].errors == (RowError(code="ENTITY_IS_DELETED"),)


def test_bulk_update_with_a_blank_id_is_ambiguous() -> None:
    upload = IngestUpload(lineage=(1,), data=b"Id,Phone\n,1\n")
    rows = _by_row(reconcile_bulk(_target("update"), upload, None, None, None))
    assert rows[1].ambiguous


def test_bulk_upsert_matches_on_the_external_id_without_case() -> None:
    target = _target("upsert", externalIdFieldName="Ext__c")
    data = b"Ext__c,Phone\nab-1,1\nAB-2,2\n"
    upload = IngestUpload(lineage=(1, 2), data=data)
    success = b'"sf__Id","sf__Created",ext__c,Phone\n"003000000000002AAA","true",ab-2,2\n'
    unprocessed = b"Ext__c,Phone\nab-1,1\n"
    rows = _by_row(reconcile_bulk(target, upload, success, None, unprocessed))
    assert rows[2].outcome is OUT.COMMITTED
    assert rows[1].outcome is OUT.UNPROCESSED


def test_the_apps_own_unprocessed_file_is_read_by_row_number() -> None:
    rows = _by_row(reconcile_bulk(_target(), INSERT, None, None, unprocessed_csv([10, 11, 12])))
    assert {r.outcome for r in rows.values()} == {OUT.UNPROCESSED}


def test_bulk_results_use_the_jobs_delimiter() -> None:
    target = _target(columnDelimiter="TAB")
    upload = IngestUpload(lineage=(1,), data=b"LastName\tEmail\nAnn\ta@x.invalid\n")
    success = b'"sf__Id"\t"sf__Created"\tLastName\tEmail\n"003000000000001AAA"\t"true"\tAnn\ta@x.invalid\n'
    assert reconcile_bulk(target, upload, success, None, None).rows[0].outcome is OUT.COMMITTED


@pytest.mark.parametrize(
    ("success", "failure"),
    [
        (b'"sf__Id","sf__Created",LastName\n"003000000000010AAA","true",Ann\n', None),
        (b'"sf__Created",LastName,Email\n"true",Ann,a@x.invalid\n', None),
        (b'"sf__Id","sf__Created",LastName,Email\n"bad id","true",Ann,a@x.invalid\n', None),
        (None, b'"sf__Id",LastName,Email\n"",Ann,a@x.invalid\n'),
        (b"\xff", None),
    ],
    ids=["column missing", "no sf__Id", "id not an id", "no sf__Error", "not utf-8"],
)
def test_an_unreadable_bulk_file_is_refused(success: bytes | None, failure: bytes | None) -> None:
    with pytest.raises(ReconcileFileError):
        reconcile_bulk(_target(), INSERT, success, failure, None)


def test_a_bulk_upload_must_hold_one_record_per_row() -> None:
    upload = IngestUpload(lineage=(1, 2), data=b"LastName\nAnn\n")
    with pytest.raises(ReconcileInputError):
        reconcile_bulk(_target(), upload, None, None, None)


@pytest.mark.parametrize(
    "data", [b"\xff\xfe\n\x00", b"LastName,Email\nAnn\n"], ids=["not utf-8", "short record"]
)
def test_an_unreadable_bulk_upload_is_refused(data: bytes) -> None:
    with pytest.raises(ReconcileInputError):
        reconcile_bulk(_target(), IngestUpload(lineage=(1,), data=data), None, None, None)


def test_a_bulk_result_row_with_the_wrong_number_of_values_is_refused() -> None:
    success = b'"sf__Id","sf__Created",LastName,Email\n"003000000000010AAA","true",Ann\n'
    with pytest.raises(ReconcileFileError):
        reconcile_bulk(_target(), INSERT, success, None, None)


def test_an_empty_bulk_file_answers_nothing() -> None:
    rec = reconcile_bulk(_target(), INSERT, b"", None, None)
    assert {r.outcome for r in rec.rows} == {OUT.UNKNOWN}


def test_a_bulk_upload_must_have_its_key_column() -> None:
    upload = IngestUpload(lineage=(1,), data=b"Phone\n1\n")
    with pytest.raises(ReconcileInputError):
        reconcile_bulk(_target("update"), upload, None, None, None)


# sf__Error


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "REQUIRED_FIELD_MISSING:Required fields are missing: [LastName]:LastName --",
            RowError(code="REQUIRED_FIELD_MISSING", fields=("LastName",)),
        ),
        (
            "FIELD_CUSTOM_VALIDATION_EXCEPTION:Phone looks wrong:Phone,Email --",
            RowError(code="FIELD_CUSTOM_VALIDATION_EXCEPTION", fields=("Phone", "Email")),
        ),
        ("ENTITY_IS_DELETED:entity is deleted:--", RowError(code="ENTITY_IS_DELETED")),
        (
            "INVALID_EMAIL_ADDRESS:Email: invalid email address: zed at x:zed at x --",
            RowError(code="INVALID_EMAIL_ADDRESS"),
        ),
        ("UNABLE_TO_LOCK_ROW", RowError(code="UNABLE_TO_LOCK_ROW")),
    ],
    ids=["one field", "two fields", "no field", "value not a field", "code only"],
)
def test_sf_error_gives_code_and_field_names_only(text: str, expected: RowError) -> None:
    assert parse_sf_error(text) == expected


@pytest.mark.parametrize("text", ["", "lower:case", "Some message"])
def test_an_sf_error_without_a_code_gives_none(text: str) -> None:
    assert parse_sf_error(text) is None


def test_a_failure_without_a_code_is_failed_with_no_errors() -> None:
    failure = b'"sf__Id","sf__Error",LastName,Email\n"","something odd",Ann,a@x.invalid\n'
    row = _by_row(reconcile_bulk(_target(), INSERT, None, failure, None))[10]
    assert (row.outcome, row.errors) == (OUT.FAILED, ())


# Error groups


def _rec(*rows: RowResult) -> Reconciliation:
    return Reconciliation(rows=rows)


def _failed(row: int, *errors: RowError) -> RowResult:
    return RowResult(row=row, outcome=OUT.FAILED, errors=errors)


def test_errors_are_grouped_by_field_and_code_largest_first() -> None:
    req = RowError(code="REQUIRED_FIELD_MISSING", fields=("LastName",))
    both = RowError(code="FIELD_CUSTOM_VALIDATION_EXCEPTION", fields=("Phone", "Email"))
    rec = _rec(
        _failed(1, req),
        _failed(2, req),
        _failed(3, both),
        _failed(4, req, RowError(code="DUPLICATE_VALUE")),
        RowResult(row=5, outcome=OUT.ROLLED_BACK, errors=(RowError(code="ALL_OR_NONE"),)),
        RowResult(row=6, outcome=OUT.COMMITTED, record_id=ID.format(6)),
        _failed(7),
    )
    groups = group_errors(rec)
    assert groups[0] == ErrorGroup(
        field="LastName", code="REQUIRED_FIELD_MISSING", rows=3, first_rows=(1, 2, 4)
    )
    rest = {(g.field, g.code): g.rows for g in groups[1:]}
    assert rest == {
        ("Phone", "FIELD_CUSTOM_VALIDATION_EXCEPTION"): 1,
        ("Email", "FIELD_CUSTOM_VALIDATION_EXCEPTION"): 1,
        (None, "DUPLICATE_VALUE"): 1,
        (None, "ALL_OR_NONE"): 1,
        (None, None): 1,
    }


def test_a_row_is_counted_once_per_group() -> None:
    err = RowError(code="X", fields=("A",))
    (group,) = group_errors(_rec(_failed(1, err, err)))
    assert group.rows == 1


def test_an_error_group_lists_only_the_first_rows() -> None:
    err = RowError(code="X")
    rec = _rec(*(_failed(n, err) for n in range(1, 30)))
    (group,) = group_errors(rec)
    assert group.rows == 29
    assert group.first_rows == tuple(range(1, MAX_FIRST_ROWS + 1))


# Retry selection


def test_retry_takes_only_rows_certainly_not_saved() -> None:
    rec = _rec(
        RowResult(row=1, outcome=OUT.COMMITTED, record_id=ID.format(1)),
        _failed(2, RowError(code="A")),
        RowResult(row=3, outcome=OUT.ROLLED_BACK, errors=(RowError(code="R"),)),
        RowResult(row=4, outcome=OUT.UNPROCESSED),
        RowResult(row=5, outcome=OUT.UNKNOWN),
        RowResult(row=6, outcome=OUT.UNKNOWN, ambiguous=True),
    )
    selection = retry_rows(rec)
    assert selection.rows == (2, 3, 4)
    assert dict(selection.held) == {
        1: HoldReason.COMMITTED,
        5: HoldReason.UNKNOWN,
        6: HoldReason.AMBIGUOUS,
    }


def test_retry_can_pick_failures_by_code() -> None:
    rec = _rec(
        _failed(1, RowError(code="A")),
        _failed(2, RowError(code="B"), RowError(code="A")),
        _failed(3, RowError(code="C")),
        _failed(4),
        RowResult(row=5, outcome=OUT.UNPROCESSED),
    )
    selection = retry_rows(rec, codes=frozenset({"A"}))
    assert selection.rows == (1, 2, 5)
    assert dict(selection.held) == {3: HoldReason.OTHER_CODE, 4: HoldReason.OTHER_CODE}


def test_retry_codes_must_be_error_codes() -> None:
    with pytest.raises(ReconcileInputError):
        retry_rows(_rec(_failed(1)), codes=frozenset({"not a code"}))
