"""INT-015: transform operations are typed commands with a version and an error strategy
(PREP-01 to 03, PREP-05, §7.2). INT-017 adds exact duplicates (PREP-04)."""

import json

import pytest
from pydantic import TypeAdapter, ValidationError

from dataloaderpp.core.transforms import (
    OPERATION_NAMES,
    Cast,
    ConvertTimeZone,
    DeduplicateExact,
    ErrorStrategy,
    FilterRows,
    MapValues,
    Operation,
    ParseDatetime,
    ParseDecimal,
    RegexReplace,
    Rename,
    Split,
    TransformBadPatternError,
    TransformBadZoneError,
    TransformBlockedError,
    TransformColumnExistsError,
    TransformColumnMissingError,
    TransformColumnTypeError,
    TransformDuplicateConflictError,
    TransformFillTypeError,
    TransformNotATableError,
    TransformResult,
    TransformSkipNotAuthorizedError,
    Trim,
    can_fail,
)

ADAPTER: TypeAdapter[Operation] = TypeAdapter(Operation)

EXAMPLES: dict[str, dict[str, object]] = {
    "trim": {"columns": ["A"]},
    "collapse_whitespace": {"columns": ["A"]},
    "change_case": {"columns": ["A"], "case": "upper"},
    "replace": {"columns": ["A"], "find": "x", "replace_with": "y"},
    "regex_replace": {"columns": ["A"], "pattern": "[0-9]+", "replace_with": "#"},
    "split": {"column": "A", "into": ["B", "C"], "separator": ","},
    "concatenate": {"columns": ["A", "B"], "into": "C"},
    "rename": {"mapping": {"A": "B"}},
    "reorder": {"columns": ["B", "A"]},
    "exclude": {"columns": ["A"]},
    "derive_copy": {"column": "A", "into": "B"},
    "cast": {"columns": ["A"], "to": "integer"},
    "blank_to_null": {"columns": ["A"]},
    "fill_null": {"columns": ["A"], "value": "n/a"},
    "filter_rows": {"conditions": [{"column": "A", "test": "not_null"}]},
    "parse_date": {"columns": ["A"], "formats": ["%Y-%m-%d"]},
    "parse_datetime": {
        "columns": ["A"],
        "formats": ["%Y-%m-%d %H:%M"],
        "source_zone": "America/New_York",
    },
    "convert_time_zone": {"columns": ["A"], "to_zone": "Europe/Paris"},
    "parse_decimal": {"columns": ["A"], "decimal_separator": ","},
    "map_values": {"columns": ["A"], "mapping": {"y": "Yes"}},
    "normalize_email": {"columns": ["A"], "lowercase": "whole"},
    "deduplicate_exact": {"keys": ["A"]},
    "null_columns": {"columns": ["A"]},
    "exclude_from_payload": {"columns": ["A", "B"]},
}


def test_every_operation_has_an_example() -> None:
    assert set(EXAMPLES) == set(OPERATION_NAMES)
    assert len(OPERATION_NAMES) == 24


@pytest.mark.parametrize("name", sorted(EXAMPLES))
def test_operation_parses_by_op_and_round_trips(name: str) -> None:
    operation = ADAPTER.validate_python({"op": name, **EXAMPLES[name]})
    assert operation.op == name
    assert operation.version == 1
    again = ADAPTER.validate_json(json.dumps(operation.model_dump(mode="json")))
    assert again == operation


def test_unknown_op_and_extra_fields_refused() -> None:
    with pytest.raises(ValidationError):
        ADAPTER.validate_python({"op": "explode", "columns": ["A"]})
    with pytest.raises(ValidationError):
        ADAPTER.validate_python({"op": "trim", "columns": ["A"], "colour": "red"})
    with pytest.raises(ValidationError):
        ADAPTER.validate_python({"op": "trim", "columns": ["A"], "version": 2})


def test_only_failing_operations_take_an_error_strategy() -> None:
    failing = {name for name in OPERATION_NAMES if can_fail(name)}
    assert failing == {
        "cast",
        "parse_date",
        "parse_datetime",
        "parse_decimal",
        "map_values",
        "normalize_email",
    }
    assert Cast(columns=["A"], to="integer").on_error is ErrorStrategy.BLOCK
    with pytest.raises(ValidationError):
        ADAPTER.validate_python({"op": "trim", "columns": ["A"], "on_error": "skip"})


def test_lineage_and_empty_column_names_refused() -> None:
    for bad in ("", "__dlpp_row"):
        with pytest.raises(ValidationError):
            Trim(columns=[bad])
    with pytest.raises(ValidationError):
        Trim(columns=[])
    with pytest.raises(ValidationError):
        Trim(columns=["A", "A"])


def test_bad_regex_refused_without_echoing_it() -> None:
    with pytest.raises(ValidationError) as caught:
        RegexReplace(columns=["A"], pattern="([unclosed", replace_with="")
    assert "unclosed" not in str(caught.value)


def test_split_and_rename_targets_must_be_unique() -> None:
    with pytest.raises(ValidationError):
        Split(column="A", into=["B"], separator=",")
    with pytest.raises(ValidationError):
        Split(column="A", into=["B", "B"], separator=",")
    with pytest.raises(ValidationError):
        Rename(mapping={"A": "C", "B": "C"})


def test_cast_scale_only_for_decimal_and_in_range() -> None:
    assert Cast(columns=["A"], to="decimal", scale=4).scale == 4
    with pytest.raises(ValidationError):
        Cast(columns=["A"], to="decimal", scale=19)
    with pytest.raises(ValidationError):
        Cast(columns=["A"], to="integer", scale=2)
    with pytest.raises(ValidationError):
        Cast(columns=["A"], to="boolean", true_values=["y"], false_values=["Y"])


def test_naive_datetime_needs_a_named_zone() -> None:
    with pytest.raises(ValidationError):
        ParseDatetime(columns=["A"], formats=["%Y-%m-%d %H:%M"])
    aware = ParseDatetime(columns=["A"], formats=["%Y-%m-%dT%H:%M:%S%z"])
    assert aware.source_zone is None
    with pytest.raises(ValidationError):
        ParseDatetime(
            columns=["A"],
            formats=["%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d %H:%M"],
        )


def test_zone_names_must_look_like_iana_names() -> None:
    for bad in ("", "local", "../etc/passwd", "UTC+5"):
        with pytest.raises(ValidationError):
            ConvertTimeZone(columns=["A"], to_zone=bad)
    assert ConvertTimeZone(columns=["A"], to_zone="UTC").to_zone == "UTC"


def test_formats_need_a_directive() -> None:
    with pytest.raises(ValidationError):
        ParseDatetime(columns=["A"], formats=["yyyy-mm-dd"], source_zone="UTC")


def test_decimal_separators_must_differ() -> None:
    with pytest.raises(ValidationError):
        ParseDecimal(columns=["A"], decimal_separator=",", grouping_separator=",")
    assert ParseDecimal(columns=["A"], decimal_separator=",", grouping_separator=".").scale == 2


def test_map_values_error_strategy_only_with_unmapped_error() -> None:
    assert MapValues(columns=["A"], mapping={"a": "b"}, unmapped="error", on_error="quarantine")
    with pytest.raises(ValidationError):
        MapValues(columns=["A"], mapping={"a": "b"}, on_error="quarantine")
    assert MapValues(columns=["A"], mapping={"a": None}).mapping == {"a": None}


def test_filter_condition_value_rules() -> None:
    with pytest.raises(ValidationError):
        FilterRows(conditions=[{"column": "A", "test": "equals"}])  # type: ignore[list-item]
    with pytest.raises(ValidationError):
        FilterRows(conditions=[{"column": "A", "test": "is_null", "value": "x"}])  # type: ignore[list-item]
    with pytest.raises(ValidationError):
        FilterRows(conditions=[{"column": "A", "test": "matches", "value": "(bad"}])  # type: ignore[list-item]
    rows = FilterRows(conditions=[{"column": "A", "test": "equals", "value": "x"}])  # type: ignore[list-item]
    assert rows.join == "all"
    assert rows.keep is True


def test_deduplicate_defaults_and_order_by_rules() -> None:
    whole = DeduplicateExact()
    assert whole.keys is None
    assert whole.survivor == "first"
    assert whole.on_conflict == "block"
    latest = DeduplicateExact(keys=["Id"], survivor="latest_by", order_by="Modified")
    assert latest.order_by == "Modified"
    for survivor in ("latest_by", "earliest_by"):
        with pytest.raises(ValidationError):
            DeduplicateExact(keys=["Id"], survivor=survivor)
    for survivor in ("first", "last", "most_complete"):
        with pytest.raises(ValidationError):
            DeduplicateExact(keys=["Id"], survivor=survivor, order_by="Modified")
    with pytest.raises(ValidationError):
        ADAPTER.validate_python({"op": "deduplicate_exact", "on_conflict": "skip"})
    with pytest.raises(ValidationError):
        DeduplicateExact(keys=["__dlpp_row"])
    with pytest.raises(ValidationError):
        DeduplicateExact(keys=["Id", "Id"])


def test_result_counts_must_add_up() -> None:
    result = TransformResult(
        rows_in=10, rows_out=7, rows_quarantined=2, rows_skipped=0, rows_filtered=1, cells_changed=3
    )
    assert result.rows_out == 7
    assert result.rows_deduplicated == 0
    deduplicated = TransformResult(
        rows_in=10,
        rows_out=6,
        rows_quarantined=1,
        rows_skipped=0,
        rows_filtered=0,
        rows_deduplicated=3,
        cells_changed=0,
    )
    assert deduplicated.rows_deduplicated == 3
    with pytest.raises(ValidationError):
        TransformResult(
            rows_in=10,
            rows_out=9,
            rows_quarantined=2,
            rows_skipped=0,
            rows_filtered=0,
            cells_changed=0,
        )


def test_error_codes_and_messages_hold_no_values() -> None:
    blocked = TransformBlockedError(count=12, rows=list(range(1, 20)))
    assert blocked.code == "transform_blocked"
    assert blocked.rows == list(range(1, 11))
    assert "12" in str(blocked)
    assert TransformSkipNotAuthorizedError().code == "transform_skip_not_authorized"
    assert TransformColumnMissingError("Amount").code == "transform_column_missing"
    assert TransformColumnExistsError("Amount").code == "transform_column_exists"
    assert TransformColumnTypeError("Amount").code == "transform_column_type"
    assert TransformBadZoneError().code == "transform_bad_zone"
    assert TransformBadPatternError().code == "transform_bad_pattern"
    assert TransformFillTypeError("Amount").code == "transform_fill_type"
    assert TransformNotATableError().code == "transform_not_a_table"
    conflict = TransformDuplicateConflictError(count=4, rows=[3, 1, 2])
    assert conflict.code == "transform_duplicate_conflict"
    assert isinstance(conflict, TransformBlockedError)
    assert conflict.rows == [3, 1, 2]
    assert "4" in str(conflict)


@pytest.mark.parametrize("name", ["null_columns", "exclude_from_payload"])
def test_whole_field_operations_refuse_the_lineage_column_and_take_no_strategy(name: str) -> None:
    """INT-019: the lineage column can't be blanked or left out, and neither operation
    can fail, so neither takes an error strategy."""
    with pytest.raises(ValidationError):
        ADAPTER.validate_python({"op": name, "columns": ["__dlpp_row"]})
    with pytest.raises(ValidationError):
        ADAPTER.validate_python({"op": name, "columns": ["A"], "on_error": "skip"})
    assert not can_fail(name)
