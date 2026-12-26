"""Sensitive field detection (INT-136, PRV-01, PRV-05, SPEC §8.1). Made-up values only."""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path

import duckdb
import polars as pl
import pytest
from pydantic import ValidationError

from dataloaderpp.core.privacy import (
    BUILT_IN,
    CATEGORY_LABELS,
    MAX_PATTERN,
    CustomRule,
    CustomRuleInvalidError,
    DetectionReport,
    FieldDetection,
    SensitiveCategory,
    confidence,
    detectors,
    name_matches,
    normalize_name,
    shape,
)
from dataloaderpp.core.profiling import ProfileNotATableError
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.privacy_scan import COLUMN_BATCH, scan_table

ROWS = 20


@pytest.fixture
def con() -> Iterator[duckdb.DuckDBPyConnection]:
    connection = duckdb.connect()
    yield connection
    connection.close()


def _table(tmp_path: Path, columns: Mapping[str, Sequence[str | None]]) -> Path:
    rows = len(next(iter(columns.values())))
    frame = pl.DataFrame(
        {LINEAGE_COLUMN: list(range(1, rows + 1)), **columns},
        schema={LINEAGE_COLUMN: pl.Int64, **dict.fromkeys(columns, pl.String)},
    )
    path = tmp_path / "table.parquet"
    frame.write_parquet(path)
    return path


def _people(rows: int = ROWS) -> dict[str, list[str | None]]:
    return {
        "FirstName": [["James", "Mary", "Linda", "David"][i % 4] for i in range(rows)],
        "Email": [f"person{i}@example.invalid" for i in range(rows)],
        "Phone": [f"(555) 010-{i:04d}" for i in range(rows)],
        "SSN__c": [f"900-0{i % 10}-{i:04d}" for i in range(rows)],
        "Birthdate": [f"1980-01-{(i % 28) + 1:02d}" for i in range(rows)],
        "MailingPostalCode": ["20175" for _ in range(rows)],
        "Member_Status__c": ["Active" for _ in range(rows)],
        "Amount": [str(i * 10) for i in range(rows)],
        "Description": [None for _ in range(rows)],
    }


def _field(report: DetectionReport, name: str) -> FieldDetection:
    return next(f for f in report.fields if f.field_id == name)


def test_names_split_on_case_and_underscores_without_the_custom_suffix() -> None:
    assert normalize_name("MailingPostalCode") == ("mailing", "postal", "code")
    assert normalize_name("Mailing_Postal_Code__c") == ("mailing", "postal", "code")
    assert normalize_name("SSN__c") == ("ssn",)
    assert name_matches("Tax_ID__c", ("tax id",))
    assert not name_matches("Syntax_Ideas__c", ("tax id",))


def test_every_supported_category_has_a_built_in_detector() -> None:
    assert {d.category for d in BUILT_IN} == set(SensitiveCategory)


def test_a_scan_flags_each_column_with_its_category_and_counts(
    tmp_path: Path, con: duckdb.DuckDBPyConnection
) -> None:
    report = scan_table(con, _table(tmp_path, _people()), BUILT_IN)

    assert report.rows == ROWS
    expected = {
        "FirstName": SensitiveCategory.NAME,
        "Email": SensitiveCategory.EMAIL,
        "Phone": SensitiveCategory.PHONE,
        "SSN__c": SensitiveCategory.SSN,
        "Birthdate": SensitiveCategory.BIRTHDATE,
        "MailingPostalCode": SensitiveCategory.POSTAL_ADDRESS,
        "Description": SensitiveCategory.FREE_TEXT,
    }
    for name, category in expected.items():
        best = _field(report, name).best
        assert best is not None, name
        assert best.category is category, name
    email = _field(report, "Email").best
    assert email is not None
    assert (email.match_count, email.scanned_count, email.level) == (ROWS, ROWS, "high")
    assert {f.field_id for f in report.flagged()} == set(expected)


def test_evidence_is_a_redacted_shape_never_a_value(
    tmp_path: Path, con: duckdb.DuckDBPyConnection
) -> None:
    report = scan_table(con, _table(tmp_path, _people()), BUILT_IN)

    ssn = _field(report, "SSN__c").best
    phone = _field(report, "Phone").best
    assert ssn is not None
    assert phone is not None
    assert ssn.evidence == ("999-99-9999",)
    assert phone.evidence == ("(999) 999-9999",)
    dumped = report.model_dump_json()
    assert "example.invalid" not in dumped
    assert "900-0" not in dumped


def test_a_long_value_shape_is_cut_and_marked() -> None:
    assert shape("Ab1-" * 10) == "Aa9-" * 6 + "…"
    assert shape("Élodie 42") == "Aaaaaa 99"


def test_nine_digits_alone_are_not_called_a_tax_id(
    tmp_path: Path, con: duckdb.DuckDBPyConnection
) -> None:
    digits = [f"{123450000 + i}" for i in range(ROWS)]
    report = scan_table(con, _table(tmp_path, {"Reference": digits, "Tax_ID__c": digits}), BUILT_IN)

    assert _field(report, "Reference").candidates == ()
    best = _field(report, "Tax_ID__c").best
    assert best is not None
    assert best.category is SensitiveCategory.TIN_EIN
    assert best.name_match


def test_a_date_is_a_birthdate_only_when_the_name_says_so(
    tmp_path: Path, con: duckdb.DuckDBPyConnection
) -> None:
    dates = [f"2026-01-{i + 1:02d}" for i in range(ROWS)]
    report = scan_table(con, _table(tmp_path, {"CloseDate": dates, "DOB": dates}), BUILT_IN)

    assert _field(report, "CloseDate").candidates == ()
    dob = _field(report, "DOB").best
    assert dob is not None
    assert dob.category is SensitiveCategory.BIRTHDATE


def test_values_flag_a_column_whose_name_says_nothing(
    tmp_path: Path, con: duckdb.DuckDBPyConnection
) -> None:
    people = _people()
    report = scan_table(
        con,
        _table(tmp_path, {"col_a": people["Email"], "col_b": people["FirstName"]}),
        BUILT_IN,
    )

    a, b = _field(report, "col_a").best, _field(report, "col_b").best
    assert a is not None
    assert b is not None
    assert (a.category, a.name_match, a.level) == (SensitiveCategory.EMAIL, False, "medium")
    assert b.category is SensitiveCategory.NAME


def test_every_value_is_read_not_a_sample(tmp_path: Path, con: duckdb.DuckDBPyConnection) -> None:
    values = ["plain"] * 9_999 + ["someone@example.invalid"]
    report = scan_table(con, _table(tmp_path, {"Ref_Code": values}), BUILT_IN)

    best = _field(report, "Ref_Code").best
    assert best is not None
    assert (best.category, best.match_count, best.scanned_count) == (
        SensitiveCategory.EMAIL,
        1,
        10_000,
    )
    assert best.level == "low"


def test_long_values_with_spaces_are_flagged_as_free_text(
    tmp_path: Path, con: duckdb.DuckDBPyConnection
) -> None:
    text = "The caller asked about the renewal and wants a call back next week please " * 2
    report = scan_table(con, _table(tmp_path, {"Extra": [text] * ROWS}), BUILT_IN)

    best = _field(report, "Extra").best
    assert best is not None
    assert (best.category, best.detector_id) == (
        SensitiveCategory.FREE_TEXT,
        "free_text.long_values",
    )


def test_business_columns_are_left_alone(tmp_path: Path, con: duckdb.DuckDBPyConnection) -> None:
    report = scan_table(con, _table(tmp_path, _people()), BUILT_IN)

    assert _field(report, "Member_Status__c").candidates == ()
    assert _field(report, "Amount").candidates == ()


def test_a_custom_rule_adds_an_alias_and_a_pattern(
    tmp_path: Path, con: duckdb.DuckDBPyConnection
) -> None:
    rule = CustomRule(
        id="legacy-member",
        category=SensitiveCategory.MEMBER_ID,
        aliases=("legacy key",),
        pattern=r"LM-[0-9]{6}",
    )
    values: list[str | None] = [f"LM-{i:06d}" for i in range(ROWS)]
    report = scan_table(
        con,
        _table(tmp_path, {"Legacy_Key__c": values, "Other": values}),
        detectors((rule,)),
        custom_rules=(rule.id,),
    )

    named, unnamed = _field(report, "Legacy_Key__c").best, _field(report, "Other").best
    assert named is not None
    assert unnamed is not None
    assert (named.detector_id, named.level) == ("custom.legacy-member", "high")
    assert (unnamed.category, unnamed.detector_version) == (SensitiveCategory.MEMBER_ID, "custom/1")
    assert report.custom_rules == ("legacy-member",)


def test_a_custom_pattern_that_is_not_valid_is_refused_before_reading(
    tmp_path: Path, con: duckdb.DuckDBPyConnection
) -> None:
    rule = CustomRule(id="bad", category=SensitiveCategory.MEMBER_ID, pattern="(unclosed")

    with pytest.raises(CustomRuleInvalidError, match="not a valid regular expression"):
        scan_table(con, _table(tmp_path, _people()), detectors((rule,)))


def test_a_backtracking_pattern_still_finishes(
    tmp_path: Path, con: duckdb.DuckDBPyConnection
) -> None:
    rule = CustomRule(id="slow", category=SensitiveCategory.MEMBER_ID, pattern="(a+)+b")
    values: list[str | None] = ["a" * 5_000] * 50

    report = scan_table(con, _table(tmp_path, {"Code": values}), detectors((rule,)))

    assert report.fields[0].field_id == "Code"


@pytest.mark.parametrize(
    "fields",
    [
        {"id": "x", "category": "email"},
        {"id": "x", "category": "email", "pattern": "a" * (MAX_PATTERN + 1)},
        {"id": "x", "category": "email", "aliases": ("___",)},
        {"id": "x", "category": "email", "pattern": "x", "needs_name": True},
        {"id": "Bad Id", "category": "email", "pattern": "x"},
    ],
)
def test_a_custom_rule_must_be_small_and_complete(fields: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        CustomRule.model_validate(fields)


def test_custom_rule_ids_must_differ() -> None:
    rule = CustomRule(id="a", category=SensitiveCategory.EMAIL, pattern="x")

    with pytest.raises(CustomRuleInvalidError, match="same ID"):
        detectors((rule, rule))


def test_wide_tables_are_read_in_batches(tmp_path: Path, con: duckdb.DuckDBPyConnection) -> None:
    columns: dict[str, list[str | None]] = {
        f"c{i:02d}": [f"p{r}@example.invalid" for r in range(5)]
        for i in range(COLUMN_BATCH * 2 + 3)
    }
    report = scan_table(con, _table(tmp_path, columns), BUILT_IN)

    assert [f.field_id for f in report.fields] == list(columns)
    assert all(f.best is not None and f.best.match_count == 5 for f in report.fields)


def test_a_file_without_the_lineage_column_is_refused(
    tmp_path: Path, con: duckdb.DuckDBPyConnection
) -> None:
    path = tmp_path / "plain.parquet"
    pl.DataFrame({"a": ["x"]}).write_parquet(path)

    with pytest.raises(ProfileNotATableError):
        scan_table(con, path, BUILT_IN)


@pytest.mark.parametrize(
    ("name_match", "has_values", "share", "expected"),
    [
        (True, True, 1.0, 0.95),
        (True, True, 0.1, 0.8),
        (True, True, 0.0, 0.5),
        (True, False, 0.0, 0.6),
        (True, True, None, 0.75),
        (False, True, 0.9, 0.8),
        (False, True, 0.4, 0.6),
        (False, True, 0.01, 0.4),
        (False, True, 0.0, 0.0),
        (False, True, None, 0.0),
    ],
)
def test_confidence(
    name_match: bool, has_values: bool, share: float | None, expected: float
) -> None:
    assert confidence(name_match=name_match, has_values=has_values, share=share) == expected


# INT-152: health conditions and diagnoses. Made-up codes and words only.


def _health(rows: int = ROWS) -> dict[str, list[str | None]]:
    codes = ["E11.9", "I10", "J45.909", "Z00.00"]
    return {
        "Primary_Diagnosis__c": [codes[i % 4] for i in range(rows)],
        "ICD10_Code__c": [codes[i % 4].replace(".", "") for i in range(rows)],
        "Chronic_Conditions__c": [["Asthma", "None", "Hypertension"][i % 3] for i in range(rows)],
        "Allergies": [["Penicillin", "Peanuts", None][i % 3] for i in range(rows)],
        "Primary_Condition__c": [f"Practice condition {'ABC'[i % 3]}" for i in range(rows)],
        "Condition__c": [codes[i % 4] if i % 4 != 1 else "E11.65" for i in range(rows)],
        "col_x": ["E11.9" for _ in range(rows)],
    }


def test_health_columns_are_flagged_as_health(
    tmp_path: Path, con: duckdb.DuckDBPyConnection
) -> None:
    report = scan_table(con, _table(tmp_path, _health()), BUILT_IN)

    for name in _health():
        best = _field(report, name).best
        assert best is not None, name
        assert best.category is SensitiveCategory.HEALTH, name
    diagnosis = _field(report, "Primary_Diagnosis__c").best
    assert diagnosis is not None
    assert (diagnosis.level, diagnosis.match_count) == ("high", ROWS)
    words = _field(report, "Chronic_Conditions__c").best
    assert words is not None
    assert (words.detector_id, words.level) == ("health.condition", "medium")
    unnamed = _field(report, "col_x").best
    assert unnamed is not None
    assert (unnamed.name_match, unnamed.detector_id) == (False, "health.icd10_dotted")


@pytest.mark.parametrize(
    ("name", "values"),
    [
        ("Condition__c", ["New", "Used", "Refurbished", "New"]),
        ("Terms_and_Conditions__c", ["Accepted", "Declined", "Accepted", "Accepted"]),
        ("Payment_Conditions__c", ["Net 30", "Net 60", "Net 30", "Due on receipt"]),
        ("Customer_Segment__c", ["B2B", "B2C", "B2B", "B2C"]),
        ("Product_Code__c", ["A12", "C30", "E11", "B07"]),
        ("Version__c", ["1.2.3", "2.0", "1.10.4", "3.1"]),
        ("Condition_Code__c", ["A1", "B2", "C3", "D4"]),
        ("Daylight_Index__c", ["D1", "D2", "D3", "D4"]),
    ],
)
def test_ordinary_columns_are_not_called_health(
    tmp_path: Path, con: duckdb.DuckDBPyConnection, name: str, values: list[str]
) -> None:
    report = scan_table(con, _table(tmp_path, {name: values * 5}), BUILT_IN)

    found = {c.category for c in _field(report, name).candidates}
    assert SensitiveCategory.HEALTH not in found


def test_health_evidence_is_a_shape_never_a_code(
    tmp_path: Path, con: duckdb.DuckDBPyConnection
) -> None:
    report = scan_table(con, _table(tmp_path, _health()), BUILT_IN)

    text = report.model_dump_json()
    for code in ("E11.9", "J45.909", "Z00.00", "Asthma", "Penicillin"):
        assert code not in text


def test_every_category_has_a_label_the_mask_page_and_gate_can_show() -> None:
    assert set(CATEGORY_LABELS) == set(SensitiveCategory)
    assert CATEGORY_LABELS[SensitiveCategory.HEALTH] == "Health condition or diagnosis"
