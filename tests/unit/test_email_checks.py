"""INT-092: email checks (SPEC §7.2, PREP-01, PREP-02, VAL-03, VAL-07). The Check emails
step tidies addresses and finds bad ones; Validate and the final pre-send check block a
bad address on a field Salesforce calls email."""

from __future__ import annotations

import json
from pathlib import Path

import polars as pl
import pytest
from pydantic import ValidationError

from dataloaderpp.connectors.salesforce.schema import parse_object_describe
from dataloaderpp.core import advisor
from dataloaderpp.core.load_settings import LoadSettings, SerializationValueError
from dataloaderpp.core.preflight import ROW_CHECKS, Readiness
from dataloaderpp.core.recipes import STEP_TYPES
from dataloaderpp.core.schema import ObjectDescribe
from dataloaderpp.core.transforms import TransformBlockedError
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.emails import EMAIL_MAX_LENGTH, email_problem
from dataloaderpp.engines.serialization import bulk_parts
from dataloaderpp.engines.transforms import REASON_COLUMN
from dataloaderpp.ui.prepare_view import PreparePresenter
from dataloaderpp.ui.validation_view import CHECK_WORDS
from tests.unit.test_preflight_engine import Run as PreflightRun
from tests.unit.test_preflight_engine import _mapping, _src
from tests.unit.test_serialization_engine import _table
from tests.unit.test_transforms_engine import Run, _op
from tests.unit.test_ui_prepare_view import FakePreviews, FakeRecipes, _content

FIXTURES = Path(__file__).parents[1] / "fixtures"


def _problem(value: str | None) -> str | None:
    frame = pl.DataFrame({"E": [value]}, schema={"E": pl.String})
    return frame.select(email_problem(pl.col("E").str.strip_chars())).item()


@pytest.mark.parametrize(
    ("value", "problem"),
    [
        ("ana.ruiz@example.com", None),
        ("o'neil+news@mail.example.co.uk", None),
        ("  eli@example.org  ", None),
        ("ben@@example.com", "email_many_at"),
        ("a@b@example.com", "email_many_at"),
        ("chen.wei example.com", "email_no_at"),
        ("@example.com", "email_no_local"),
        ("dana@example", "email_no_dot"),
        ("dana@.example.com", "email_no_dot"),
        ("dana@example.com.", "email_no_dot"),
        ("dana smith@example.com", "email_space"),
        ("x" * 70 + "@example.com", "email_too_long"),
    ],
)
def test_each_rule(value: str, problem: str | None) -> None:
    assert _problem(value) == problem


def test_eighty_characters_is_the_limit() -> None:
    assert EMAIL_MAX_LENGTH == 80
    assert _problem("x" * 68 + "@example.com") is None
    assert _problem("x" * 69 + "@example.com") == "email_too_long"


@pytest.fixture
def run(tmp_path: Path) -> Run:
    r = Run(tmp_path)
    r.table({"Email": [" Ana.Ruiz@Example.COM ", "ben@@example.com", None, "  ", "eli@x.org"]})
    return r


def test_the_domain_is_lowercased_and_the_local_part_kept(run: Run) -> None:
    result = run.apply("normalize_email", columns=["Email"], if_bad="clear")
    assert run.col("Email") == ["Ana.Ruiz@example.com", None, None, "  ", "eli@x.org"]
    assert result.rows_out == 5


def test_the_whole_address_when_picked(run: Run) -> None:
    run.apply("normalize_email", columns=["Email"], lowercase="whole", if_bad="clear")
    assert run.col("Email")[0] == "ana.ruiz@example.com"


def test_stop_is_the_default(run: Run) -> None:
    with pytest.raises(TransformBlockedError) as error:
        run.apply("normalize_email", columns=["Email"])
    assert "ben" not in str(error.value)


def test_set_bad_rows_aside(run: Run) -> None:
    result = run.apply("normalize_email", columns=["Email"], on_error="quarantine")
    assert result.rows_quarantined == 1
    assert run.col(LINEAGE_COLUMN) == [1, 3, 4, 5]
    assert run.quarantined()[REASON_COLUMN].to_list() == ["email_many_at"]


def test_clear_keeps_the_row(run: Run) -> None:
    result = run.apply("normalize_email", columns=["Email"], if_bad="clear")
    assert result.rows_quarantined == 0
    assert run.col(LINEAGE_COLUMN) == [1, 2, 3, 4, 5]


def test_clear_takes_no_error_choice() -> None:
    with pytest.raises(ValidationError):
        _op("normalize_email", columns=["Email"], if_bad="clear", on_error="quarantine")


def test_the_step_is_in_recipes() -> None:
    assert "normalize_email" in STEP_TYPES


# Validate and the final pre-send check


EMAIL_FIELD = {
    "name": "Work_Email__c",
    "label": "Work Email",
    "type": "email",
    "length": 80,
    "createable": True,
    "updateable": True,
    "nillable": True,
}


def _account() -> ObjectDescribe:
    data = json.loads((FIXTURES / "schema" / "account.json").read_bytes())
    data["fields"].append(EMAIL_FIELD)
    return parse_object_describe(json.dumps(data).encode())


def test_a_bad_email_blocks_in_validate(tmp_path: Path) -> None:
    assert ROW_CHECKS["bad_email"] is Readiness.BLOCKED
    run = PreflightRun(tmp_path)
    run(
        {"Name": ["A", "B", "C"], "Work_Email__c": ["a@example.com", "dana@example", None]},
        _mapping("insert", _src("Name", "Work_Email__c")),
        _account(),
    )
    assert run.found() == {(2, "Work_Email__c", "bad_email")}


def test_a_text_field_is_not_checked(tmp_path: Path) -> None:
    run = PreflightRun(tmp_path)
    run({"Name": ["dana@example"]}, _mapping("insert", _src("Name")), _account())
    assert run.found() == set()


def test_the_final_check_refuses_a_bad_email(tmp_path: Path) -> None:
    mapping = _mapping(
        "insert",
        [{"target": "Name", "source": "Name"}, {"target": "Work_Email__c", "source": "E"}],
    )
    table = _table(tmp_path, {"Name": ["A", "B"], "E": ["a@example.com", "ben@@example.com"]})
    with pytest.raises(SerializationValueError) as error:
        bulk_parts(table, mapping, _account(), LoadSettings())
    assert [(p.field, p.check, p.rows) for p in error.value.problems] == [
        ("Work_Email__c", "bad_email", 1)
    ]
    assert "ben" not in error.value.message


def test_the_check_reads_in_words() -> None:
    assert CHECK_WORDS["bad_email"][0] == "Email is not a valid address"
    assert vars(advisor)["_CHECKS"]["bad_email"][0] == "are not valid email addresses"


# Prepare


def _presenter(tmp_path: Path) -> PreparePresenter:
    p = PreparePresenter(FakePreviews(_content()), FakeRecipes(tmp_path, _content()))
    p.set_workspace("ws_1", "client_1")
    return p


def test_check_emails_is_offered_in_values() -> None:
    menu = dict(PreparePresenter.add_menu())
    assert ("Check emails", "normalize_email") in [(label, op) for label, op, _ in menu["Values"]]


def test_a_mail_column_suggests_check_emails_first() -> None:
    assert PreparePresenter.column_suggestions("Work_Email")[0] == (
        "Check emails",
        "normalize_email",
    )
    assert PreparePresenter.column_suggestions("Name")[0][1] != "normalize_email"


def test_the_bad_address_choice_is_three_radios(tmp_path: Path) -> None:
    p = _presenter(tmp_path)
    p.add_step("normalize_email", "Name")
    specs = {spec.name: spec for spec in p.form()}
    assert "if_bad" not in specs
    choice = specs["on_error"]
    assert choice.label == "If an address is bad"
    assert choice.choices == ("block", "quarantine", "clear")
    assert choice.choice_labels == (
        "Stop and show me the rows",
        "Set those rows aside",
        "Clear the address, keep the row",
    )
    assert specs["lowercase"].choice_labels == (
        "Lowercase the part after the @",
        "Lowercase the whole address",
    )
    p.set_field("on_error", "clear")
    p.apply()
    saved = p.recipe().steps[0].model_dump(mode="json")
    assert (saved["if_bad"], saved["on_error"]) == ("clear", "block")
    p.select_step(0)
    assert {spec.name: spec for spec in p.form()}["on_error"].value == "clear"
