"""INT-009: CSV import contracts (EXP-01, §5.2)."""

import pytest

from dataloaderpp.core.errors import ContractError, parse_contract
from dataloaderpp.core.imports import (
    CsvEmptyError,
    CsvEncodingError,
    CsvMalformedError,
    CsvOptions,
    CsvReservedColumnError,
    RejectedLine,
    RejectReason,
)


def test_defaults() -> None:
    options = CsvOptions()
    assert options.encoding == "utf-8"
    assert options.delimiter == ","
    assert options.quote == '"'
    assert options.header is True
    assert options.skip_malformed is False


@pytest.mark.parametrize(
    "fields",
    [
        {"delimiter": ";;"},
        {"delimiter": ""},
        {"quote": "''"},
        {"delimiter": '"', "quote": '"'},
        {"delimiter": "\n"},
        {"quote": "\r"},
        {"encoding": "utf-32"},
        {"encoding": "utf-8-sig"},
    ],
)
def test_bad_options_are_refused(fields: dict[str, object]) -> None:
    with pytest.raises(ContractError):
        parse_contract(CsvOptions, fields)


def test_malformed_error_quotes_line_numbers_only() -> None:
    lines = tuple(RejectedLine(line=n, reason=RejectReason.TOO_MANY_COLUMNS) for n in range(3, 30))
    error = CsvMalformedError(lines)
    assert error.code == "csv_malformed"
    assert error.lines == lines
    assert "27 malformed lines" in error.message
    assert "line 3" in error.message


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (CsvEncodingError("latin-1"), "csv_encoding"),
        (CsvEmptyError(), "csv_empty"),
        (CsvReservedColumnError(), "csv_reserved_column"),
    ],
)
def test_errors_have_codes(error: Exception, code: str) -> None:
    assert getattr(error, "code") == code  # noqa: B009 - ClassVar on the class


# INT-010: XLSX contracts (EXP-01, T-06)


def test_xlsx_defaults() -> None:
    from dataloaderpp.core.imports import XlsxOptions

    options = XlsxOptions()
    assert options.sheet_name is None
    assert options.sheet_number is None
    assert options.header is True


@pytest.mark.parametrize(
    "fields",
    [
        {"sheet_name": "A", "sheet_number": 1},
        {"sheet_number": 0},
        {"sheet_name": ""},
        {"sheet_name": "x" * 32},
        {"unknown": True},
    ],
)
def test_bad_xlsx_options_are_refused(fields: dict[str, object]) -> None:
    from dataloaderpp.core.imports import XlsxOptions

    with pytest.raises(ContractError):
        parse_contract(XlsxOptions, fields)


def test_xlsx_errors_have_codes_and_quote_no_name() -> None:
    from dataloaderpp.core.imports import (
        XlsxEmptySheetError,
        XlsxInvalidError,
        XlsxReservedColumnError,
        XlsxSheetNotFoundError,
        XlsxTooLargeError,
    )

    cases = [
        (XlsxInvalidError(), "xlsx_invalid"),
        (XlsxTooLargeError(), "xlsx_too_large"),
        (XlsxSheetNotFoundError(3), "xlsx_sheet_not_found"),
        (XlsxEmptySheetError(), "xlsx_empty_sheet"),
        (XlsxReservedColumnError(), "xlsx_reserved_column"),
    ]
    for error, code in cases:
        assert error.code == code
    assert str(XlsxSheetNotFoundError(1)) == (
        "The workbook has no such sheet; it has 1 sheet. Run dlpp sheets to list them."
    )
    assert "3 sheets" in str(XlsxSheetNotFoundError(3))


def test_xlsx_import_record_keeps_no_names() -> None:
    from dataloaderpp.core.imports import XlsxImportRecord

    assert set(XlsxImportRecord.model_fields) == {
        "source_artifact_id",
        "table_artifact_id",
        "source_sha256",
        "sheet_number",
        "header",
        "column_count",
        "step_version",
        "created_at",
    }


# INT-051: delimiter guess and Parquet import


def test_delimiter_guess_contract() -> None:
    from dataloaderpp.core.imports import DelimiterGuess

    guess = DelimiterGuess(delimiter="|", consistent=True, records_checked=3)
    assert guess.delimiter == "|"
    for bad in ({"delimiter": "||"}, {"delimiter": ""}, {"records_checked": -1}):
        fields: dict[str, object] = {"delimiter": ",", "consistent": True, "records_checked": 1}
        fields.update(bad)
        with pytest.raises(ContractError):
            parse_contract(DelimiterGuess, fields)


def test_parquet_errors_have_codes_and_quote_no_name() -> None:
    from dataloaderpp.core.imports import (
        MAX_PARQUET_UNCOMPRESSED,
        ParquetInvalidError,
        ParquetReservedColumnError,
        ParquetTooLargeError,
        ParquetUnsupportedColumnError,
    )

    cases = [
        (ParquetInvalidError(), "parquet_invalid"),
        (ParquetTooLargeError(), "parquet_too_large"),
        (ParquetUnsupportedColumnError((2,)), "parquet_unsupported_column"),
        (ParquetReservedColumnError(), "parquet_reserved_column"),
    ]
    for error, code in cases:
        assert error.code == code
    assert MAX_PARQUET_UNCOMPRESSED == 1024 * 1024 * 1024
    assert str(ParquetUnsupportedColumnError((4,))) == (
        "Column 4 holds binary or nested values, which can't be imported as text."
    )
    assert "Columns 1 and 3 hold" in str(ParquetUnsupportedColumnError((1, 3)))
    assert "1024 MiB" in str(ParquetTooLargeError())


def test_parquet_import_record_keeps_no_names() -> None:
    from dataloaderpp.core.imports import ParquetImportRecord

    assert set(ParquetImportRecord.model_fields) == {
        "source_artifact_id",
        "table_artifact_id",
        "source_sha256",
        "column_count",
        "step_version",
        "created_at",
    }


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16", "cp1252", "latin-1"])
def test_supported_encodings(encoding: str) -> None:
    assert parse_contract(CsvOptions, {"encoding": encoding}).encoding == encoding


def test_encoding_error_points_to_cp1252() -> None:
    message = CsvEncodingError("utf-8").message
    assert "utf-8" in message
    assert "cp1252" in message
