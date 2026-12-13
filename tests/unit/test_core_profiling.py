"""INT-011: profiling contracts (EXP-03 to EXP-06)."""

import pytest

from dataloaderpp.core.errors import ContractError, parse_contract
from dataloaderpp.core.profiling import (
    ColumnFlag,
    InferredType,
    Method,
    ProfileNotATableError,
    ProfileOptions,
)


def test_defaults_are_exact_and_hold_no_values() -> None:
    options = ProfileOptions()
    assert options.sample_rows is None
    assert options.top_values == 10
    assert options.include_values is False
    assert options.high_cardinality_ratio == 0.9


@pytest.mark.parametrize(
    "data",
    [
        {"sample_rows": 10},
        {"top_values": -1},
        {"top_values": 1000},
        {"high_cardinality_ratio": 0},
        {"high_cardinality_ratio": 1.5},
        {"unknown": True},
    ],
)
def test_bad_options_refused(data: dict[str, object]) -> None:
    with pytest.raises(ContractError):
        parse_contract(ProfileOptions, data)


def test_sampled_method_needs_a_size_and_exact_has_none() -> None:
    assert Method(kind="exact").sample_size is None
    assert Method(kind="sampled", sample_size=5000).sample_size == 5000
    with pytest.raises(ContractError):
        parse_contract(Method, {"kind": "sampled"})
    with pytest.raises(ContractError):
        parse_contract(Method, {"kind": "exact", "sample_size": 10})


def test_enums_are_stable() -> None:
    assert [t.value for t in InferredType] == [
        "empty",
        "boolean",
        "integer",
        "decimal",
        "date",
        "datetime",
        "text",
    ]
    assert {f.value for f in ColumnFlag} == {
        "all_null",
        "constant",
        "high_cardinality",
        "mixed_format",
        "candidate_id",
    }


def test_error_has_a_code_and_no_input() -> None:
    error = ProfileNotATableError()
    assert error.code == "profile_not_a_table"
    assert "table" in str(error)
