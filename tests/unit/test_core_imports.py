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
        {"encoding": "cp1252"},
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
