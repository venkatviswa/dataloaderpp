"""INT-135: which fields get made-up values, and the values themselves.

Every describe here is synthetic, built in the test; no row comes from any org.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

import polars as pl
import pytest
from faker.providers.address.en_US import Provider as UsAddress

from dataloaderpp.core.fake_data import (
    LOCALES,
    MAX_ROWS,
    FakeDataNothingToFillError,
    FakeDataRequestError,
    FakeKind,
    FakeRequest,
    SkipReason,
    plan_fake_fields,
)
from dataloaderpp.core.schema import FieldInfo, ObjectDescribe, PicklistEntry
from dataloaderpp.engines.fake_rows import make_rows

US = "gA=="  # describe's validFor bitmap: bit 0, the first controlling value
CA = "QA=="  # bit 1, the second
FALSE = "gA=="  # a checkbox controller: bit 0 is false
TRUE = "QA=="


def text(name: str, length: int = 80, **extra: Any) -> FieldInfo:
    base: dict[str, Any] = {
        "name": name,
        "label": name,
        "type": "string",
        "length": length,
        "createable": True,
        "updateable": True,
        "nillable": True,
    }
    return FieldInfo.model_validate(base | extra)


def typed(name: str, kind: str, **extra: Any) -> FieldInfo:
    return text(name, type=kind, **extra)


def pick(value: str, *, active: bool = True, valid_for: str | None = None) -> PicklistEntry:
    return PicklistEntry(value=value, label=value, active=active, valid_for=valid_for)


def picklist(name: str, *values: PicklistEntry, **extra: Any) -> FieldInfo:
    return typed(name, "picklist", length=255, picklist_values=values, **extra)


def contact(*extra: FieldInfo) -> ObjectDescribe:
    fields = (
        typed("Id", "id", createable=False),
        text("FirstName", 40),
        text("LastName", 80, nillable=False),
        typed("Email", "email"),
        typed("Phone", "phone", length=40),
        text("Title", 128),
        text("MailingStreet", 255, type="textarea"),
        text("MailingCity", 40),
        text("MailingState", 80),
        text("MailingPostalCode", 20),
        text("MailingCountry", 80),
        typed("MailingLatitude", "double", precision=18, scale=15),
        picklist(
            "MailingCountryCode",
            pick("US"),
            pick("CA"),
        ),
        picklist(
            "MailingStateCode",
            pick("VA", valid_for=US),
            pick("WI", valid_for=US),
            pick("CA", valid_for=US),
            pick("ON", valid_for=CA),
            pick("GU", valid_for=US, active=False),
            dependent_picklist=True,
            controller_name="MailingCountryCode",
        ),
        typed("AccountId", "reference", reference_to=("Account",)),
        typed("Full_Name__c", "string", calculated=True, createable=False, custom=True),
        typed("Contact_Number__c", "string", auto_number=True, createable=False, custom=True),
        typed("Birthdate", "date"),
        typed("LastContacted__c", "datetime", custom=True),
        typed("Best_Time__c", "time", custom=True),
        typed("Do_Not_Call__c", "boolean", nillable=False, custom=True),
        typed("Visits__c", "double", precision=3, scale=0, custom=True),
        typed("Score__c", "percent", precision=5, scale=2, custom=True),
        typed("Budget__c", "currency", precision=8, scale=2, custom=True),
        typed("Notes__c", "textarea", length=32000, custom=True),
        typed("Website__c", "url", length=255, custom=True),
        text("Legacy_Key__c", 20, external_id=True, unique=True, custom=True),
        picklist("LeadSource", pick("Web"), pick("Phone"), pick("Retired", active=False)),
        typed(
            "Interests__c",
            "multipicklist",
            length=4099,
            picklist_values=(
                pick("Golf"),
                pick("Tennis"),
                pick("Chess"),
                pick("Old", active=False),
            ),
            custom=True,
        ),
        typed("Photo__c", "anyType", custom=True),
        typed("Secret__c", "encryptedstring", custom=True),
        text("Unknown_Access__c", createable=None, custom=True),
        picklist("Empty__c", pick("Gone", active=False), custom=True),
        typed("Active__c", "boolean", custom=True),
        picklist(
            "Tier__c",
            pick("None", valid_for=FALSE),
            pick("Gold", valid_for=TRUE),
            dependent_picklist=True,
            controller_name="Active__c",
            custom=True,
        ),
        *extra,
    )
    return ObjectDescribe(name="Contact", label="Contact", fields=fields)


def kinds(describe: ObjectDescribe, **options: Any) -> dict[str, str]:
    return {c.name: c.kind.value for c in plan_fake_fields(describe, **options).columns}


def reasons(describe: ObjectDescribe, **options: Any) -> dict[str, str]:
    return {s.field: s.reason.value for s in plan_fake_fields(describe, **options).skipped}


def rows(describe: ObjectDescribe, n: int = 500, seed: int = 7, **request: Any) -> pl.DataFrame:
    plan = plan_fake_fields(describe, required_only=request.pop("required_only", False))
    return make_rows(plan, FakeRequest(rows=n, seed=seed, **request)).frame


# The plan ------------------------------------------------------------------------------


def test_each_settable_field_gets_a_kind() -> None:
    found = kinds(contact())
    assert found == {
        "FirstName": "first_name",
        "LastName": "last_name",
        "Email": "email",
        "Phone": "phone",
        "Title": "job_title",
        "MailingStreet": "street",
        "MailingCity": "city",
        "MailingPostalCode": "postal_code",
        "MailingCountryCode": "country_code",
        "MailingStateCode": "state_code",
        "Birthdate": "date",
        "LastContacted__c": "datetime",
        "Best_Time__c": "time",
        "Do_Not_Call__c": "boolean",
        "Visits__c": "decimal",
        "Score__c": "percent",
        "Budget__c": "decimal",
        "Notes__c": "textarea",
        "Website__c": "url",
        "Legacy_Key__c": "unique_text",
        "LeadSource": "picklist",
        "Interests__c": "multipicklist",
        "Active__c": "boolean",
        "Tier__c": "picklist",
    }


def test_every_other_field_says_why() -> None:
    assert reasons(contact()) == {
        "Id": "not_createable",
        "MailingState": "filled_by_code",
        "MailingCountry": "filled_by_code",
        "MailingLatitude": "geolocation",
        "AccountId": "lookup",
        "Full_Name__c": "not_createable",
        "Contact_Number__c": "not_createable",
        "Photo__c": "unsupported_type",
        "Secret__c": "unsupported_type",
        "Unknown_Access__c": "access_unknown",
        "Empty__c": "no_picklist_values",
    }


def test_a_formula_or_auto_number_that_says_createable_is_still_left_out() -> None:
    odd = contact(
        typed("Odd_Formula__c", "string", calculated=True, custom=True),
        typed("Odd_Number__c", "string", auto_number=True, custom=True),
    )
    found = reasons(odd)
    assert found["Odd_Formula__c"] == "formula"
    assert found["Odd_Number__c"] == "auto_number"


def test_without_code_fields_the_state_and_country_text_is_filled() -> None:
    plain = ObjectDescribe(
        name="Lead",
        label="Lead",
        fields=(text("LastName", nillable=False), text("Company"), text("State"), text("Country")),
    )
    assert kinds(plain) == {
        "LastName": "last_name",
        "Company": "company",
        "State": "state",
        "Country": "country",
    }


def test_a_dependent_picklist_without_its_controller_is_left_out() -> None:
    lonely = ObjectDescribe(
        name="Case",
        label="Case",
        fields=(
            text("Subject"),
            typed("Type", "picklist", createable=False, picklist_values=(pick("A"),)),
            picklist(
                "Sub__c", pick("x", valid_for=US), dependent_picklist=True, controller_name="Type"
            ),
        ),
    )
    assert reasons(lonely)["Sub__c"] == "controller_not_filled"


def test_required_only_fills_what_must_have_a_value() -> None:
    found = kinds(contact(), required_only=True)
    assert found == {"LastName": "last_name"}
    assert reasons(contact(), required_only=True)["Email"] == "optional"


def test_a_required_field_that_cant_be_filled_is_a_finding() -> None:
    describe = contact(
        typed("Region__c", "reference", nillable=False, reference_to=("Region__c",), custom=True)
    )
    missing = plan_fake_fields(describe).required_missing
    assert [(m.field, m.reason) for m in missing] == [("Region__c", SkipReason.LOOKUP)]


def test_a_checkbox_or_defaulted_field_is_never_required() -> None:
    describe = contact(typed("OwnerId", "reference", nillable=False, defaulted_on_create=True))
    assert plan_fake_fields(describe).required_missing == ()


def test_account_name_is_a_company_and_another_objects_name_is_a_record_name() -> None:
    account = ObjectDescribe(name="Account", label="Account", fields=(text("Name"),))
    widget = ObjectDescribe(name="Widget__c", label="Widget", fields=(text("Name"),))
    assert kinds(account) == {"Name": "company"}
    assert kinds(widget) == {"Name": "record_name"}


def test_an_object_with_nothing_to_fill_is_refused() -> None:
    bare = ObjectDescribe(
        name="Thing", label="Thing", fields=(typed("Id", "id", createable=False),)
    )
    with pytest.raises(FakeDataNothingToFillError):
        plan_fake_fields(bare)


@pytest.mark.parametrize(
    "request_args",
    [
        {"rows": 0, "seed": 1},
        {"rows": MAX_ROWS + 1, "seed": 1},
        {"rows": True, "seed": 1},
        {"rows": 10, "seed": -1},
        {"rows": 10, "seed": 2**31},
        {"rows": 10, "seed": 1, "locale": "xx_XX"},
    ],
)
def test_a_bad_request_is_refused(request_args: dict[str, Any]) -> None:
    with pytest.raises(FakeDataRequestError):
        FakeRequest(**request_args)


# The rows ------------------------------------------------------------------------------


def test_the_same_seed_makes_the_same_rows_and_another_seed_others() -> None:
    first = rows(contact(), seed=11)
    assert first.equals(rows(contact(), seed=11))
    assert not first.equals(rows(contact(), seed=12))


def test_adding_a_field_leaves_the_other_columns_as_they_were() -> None:
    before = rows(contact(), seed=3)
    after = rows(contact(text("Nickname__c", custom=True)), seed=3)
    assert after.drop("Nickname__c").equals(before)


def test_every_value_fits_its_field() -> None:
    describe = contact()
    frame = rows(describe, n=1000)
    for column in plan_fake_fields(describe).columns:
        limit = column.max_length
        if limit:
            longest = frame[column.name].str.len_chars().max()
            assert isinstance(longest, int)
            assert longest <= limit, column.name
    assert frame["Notes__c"].str.len_chars().max() <= 255  # type: ignore[operator]


def test_emails_dont_repeat_and_all_end_in_example_com() -> None:
    frame = rows(contact(), n=MAX_ROWS)
    emails = frame["Email"]
    assert emails.n_unique() == MAX_ROWS
    assert emails.str.ends_with("@example.com").all()
    assert emails.str.contains(r"^[a-z0-9.]+@example\.com$").all()


def test_phones_urls_and_unique_keys_are_safe() -> None:
    frame = rows(contact(), n=2000)
    assert frame["Phone"].str.contains(r"^\(\d{3}\) 555-01\d{2}$").all()
    assert frame["Website__c"].str.starts_with("https://www.example.com/").all()
    assert frame["Legacy_Key__c"].n_unique() == 2000


def test_picklists_use_active_values_and_respect_their_controller() -> None:
    frame = rows(contact(), n=2000)
    assert set(frame["LeadSource"].unique()) == {"Web", "Phone"}
    interests = {part for value in frame["Interests__c"] for part in value.split(";")}
    assert interests <= {"Golf", "Tennis", "Chess"}
    pairs = set(frame.select("Active__c", "Tier__c").unique().iter_rows())
    assert pairs == {("false", "None"), ("true", "Gold")}


def test_state_codes_are_allowed_for_their_country_code() -> None:
    frame = rows(contact(), n=2000)
    assert set(frame["MailingCountryCode"].unique()) == {"US"}
    assert set(frame["MailingStateCode"].unique()) <= {"VA", "WI", "CA"}


def test_en_us_zip_codes_belong_to_their_state() -> None:
    plain = ObjectDescribe(
        name="Lead",
        label="Lead",
        fields=(text("LastName", nillable=False), text("State"), text("PostalCode")),
    )
    frame = rows(plain, n=3000)
    for state, zip_code in frame.select("State", "PostalCode").iter_rows():
        low, high = UsAddress.states_postcode[state]
        assert low <= int(zip_code) <= high, (state, zip_code)


def test_zip_codes_follow_the_state_code_too() -> None:
    frame = rows(contact(), n=1000)
    for state, zip_code in frame.select("MailingStateCode", "MailingPostalCode").iter_rows():
        low, high = UsAddress.states_postcode[state]
        assert low <= int(zip_code) <= high


def test_numbers_and_dates_fit_their_type() -> None:
    frame = rows(contact(), n=2000)
    assert frame["Visits__c"].cast(pl.Int64).is_between(0, 999).all()
    assert frame["Budget__c"].str.contains(r"^\d{1,6}\.\d{2}$").all()
    assert frame["Score__c"].cast(pl.Float64).is_between(0, 100).all()
    days = frame["Birthdate"].str.to_date()
    assert days.min() >= date(2020, 1, 1)  # type: ignore[operator]
    assert days.max() <= date(2026, 12, 31)  # type: ignore[operator]
    assert frame["LastContacted__c"].str.contains(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$").all()
    assert frame["Best_Time__c"].str.contains(r"^\d\d:\d\d:00\.000Z$").all()
    assert set(frame["Do_Not_Call__c"].unique()) == {"true", "false"}


def test_a_row_keeps_one_person() -> None:
    frame = rows(contact(), n=200)
    for first, _last, email in frame.select("FirstName", "LastName", "Email").iter_rows():
        local = email.split("@")[0]
        assert re.sub(r"[^a-z]", "", first.lower())[:3] in local


def test_a_unique_field_too_short_for_the_rows_is_left_out() -> None:
    describe = contact(text("Tiny_Key__c", 2, unique=True, custom=True))
    plan = plan_fake_fields(describe)
    made = make_rows(plan, FakeRequest(rows=500, seed=1))
    assert "Tiny_Key__c" not in made.frame.columns
    assert ("Tiny_Key__c", SkipReason.TOO_SHORT_FOR_UNIQUE) in {
        (s.field, s.reason) for s in made.plan.skipped
    }
    fits = make_rows(plan, FakeRequest(rows=99, seed=1)).frame["Tiny_Key__c"]
    assert fits.n_unique() == 99


@pytest.mark.parametrize("locale", LOCALES)
def test_every_locale_makes_rows_with_plain_emails(locale: str) -> None:
    frame = rows(contact(), n=300, locale=locale)
    assert frame.height == 300
    assert frame["Email"].str.contains(r"^[a-z0-9.]+@example\.com$").all()
    assert frame["MailingCity"].null_count() == 0


def test_a_locale_whose_country_isnt_in_the_picklist_takes_another_value() -> None:
    frame = rows(contact(), n=200, locale="de_DE")
    assert set(frame["MailingCountryCode"].unique()) <= {"US", "CA"}
    for country, state in frame.select("MailingCountryCode", "MailingStateCode").iter_rows():
        assert state in ({"VA", "WI", "CA"} if country == "US" else {"ON"})


def test_every_value_is_text() -> None:
    frame = rows(contact(), n=10)
    assert set(frame.dtypes) == {pl.String}
    assert frame.columns == [c.name for c in plan_fake_fields(contact()).columns]
    assert FakeKind.PICKLIST.value == "picklist"
