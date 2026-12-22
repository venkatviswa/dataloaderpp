"""INT-025: the SOQL workbench's statement checks, count preview and fingerprints (§9.2)."""

import hashlib

import pytest

from dataloaderpp.core.bulk_query import QueryOperation
from dataloaderpp.core.soql import (
    DEFAULT_ROW_CAP,
    MAX_SOQL_CHARS,
    QueryScope,
    SoqlBulkUnsupportedError,
    SoqlInputError,
    SoqlNotAQueryError,
    SoqlWritesError,
    bulk_refusal,
    check_bulk,
    count_soql,
    fingerprint,
    parse_select,
    query_sha256,
    without_order_by,
)
from tests.unit._reads_fakes import SOURCE_ORG

MOCKUP = (
    "SELECT Id, Name, BillingState, AnnualRevenue, Legacy_Key__c\n"
    "FROM Account\n"
    "WHERE BillingState IN ('VA', 'MD')\n"
    "ORDER BY Name\n"
    "LIMIT 5000"
)


def test_the_mockup_query_reads_as_a_select() -> None:
    statement = parse_select(MOCKUP)
    assert statement.object_name == "Account"
    assert statement.fields == ("Id", "Name", "BillingState", "AnnualRevenue", "Legacy_Key__c")
    assert statement.filtered is True
    assert statement.limit == 5000
    assert statement.aggregate is False


def test_count_keeps_from_where_and_with_and_drops_the_rest() -> None:
    assert count_soql(parse_select(MOCKUP)) == (
        "SELECT COUNT() FROM Account WHERE BillingState IN ('VA', 'MD')"
    )
    with_clause = parse_select(
        "SELECT Id FROM Knowledge__kav WITH DATA CATEGORY Geography__c AT usa__c LIMIT 10"
    )
    assert count_soql(with_clause) == (
        "SELECT COUNT() FROM Knowledge__kav WITH DATA CATEGORY Geography__c AT usa__c"
    )
    assert count_soql(parse_select("select id from Contact")) == "SELECT COUNT() FROM Contact"


def test_keywords_inside_quotes_are_values_not_clauses() -> None:
    statement = parse_select(
        "SELECT Id FROM Account WHERE Name = 'Smith; LIMIT 2 FROM Lead ORDER BY x' LIMIT 3"
    )
    assert statement.object_name == "Account"
    assert statement.limit == 3
    assert count_soql(statement) == (
        "SELECT COUNT() FROM Account WHERE Name = 'Smith; LIMIT 2 FROM Lead ORDER BY x'"
    )


def test_escaped_quotes_stay_inside_the_value() -> None:
    statement = parse_select(r"SELECT Id FROM Contact WHERE LastName = 'O\'Brien' LIMIT 1")
    assert statement.limit == 1
    assert statement.object_name == "Contact"


def test_relationship_fields_and_subqueries_are_fields() -> None:
    statement = parse_select(
        "SELECT Id, Owner.Name, (SELECT Id FROM Contacts WHERE Email != null) FROM Account"
    )
    assert statement.fields == (
        "Id",
        "Owner.Name",
        "(SELECT Id FROM Contacts WHERE Email != null)",
    )
    assert statement.object_name == "Account"
    assert statement.filtered is False


def test_aggregates_get_no_count_preview() -> None:
    grouped = parse_select("SELECT BillingState, COUNT(Id) FROM Account GROUP BY BillingState")
    assert grouped.aggregate is True
    assert count_soql(grouped) is None
    assert count_soql(parse_select("SELECT COUNT() FROM Account")) is None


@pytest.mark.parametrize(
    ("soql", "named"),
    [
        ("SELECT FORMAT(SUM(Amount)) FROM Opportunity", "SUM()"),
        ("SELECT convertCurrency(MAX(Amount)) FROM Opportunity", "MAX()"),
        ("SELECT format( count(Id) ) FROM Opportunity", "COUNT()"),
    ],
)
def test_an_aggregate_inside_format_or_convert_currency_is_an_aggregate(
    soql: str, named: str
) -> None:
    """0.4.0 review: FORMAT( and convertCurrency( wrap an aggregate without hiding it, so
    there is no count preview and Bulk refuses it."""
    assert parse_select(soql).aggregate is True
    assert count_soql(parse_select(soql)) is None
    reason = bulk_refusal(soql)
    assert reason is not None
    assert named in reason


def test_an_aggregate_in_a_child_query_inside_format_is_not_the_querys() -> None:
    soql = "SELECT Id, FORMAT(Amount), (SELECT FORMAT(SUM(Amount)) FROM Lines) FROM Order"
    assert parse_select(soql).aggregate is False


@pytest.mark.parametrize(
    "text",
    [
        "DELETE FROM Account",
        "UPDATE Account SET Name = 'x'",
        "INSERT INTO Account (Name) VALUES ('x')",
        "FIND {Acme} IN ALL FIELDS RETURNING Account",
        "System.debug('hi');",
        "selectx Id FROM Account",
    ],
)
def test_anything_but_select_is_refused(text: str) -> None:
    with pytest.raises(SoqlNotAQueryError) as caught:
        parse_select(text)
    assert "Only SELECT queries run here" in str(caught.value)
    assert "Account" not in str(caught.value)


@pytest.mark.parametrize(
    "text",
    [
        "SELECT Id FROM Account FOR UPDATE",
        "SELECT Id FROM Account LIMIT 1 FOR VIEW",
        "SELECT Id FROM Account for reference",
    ],
)
def test_for_clauses_change_the_org_and_are_refused(text: str) -> None:
    with pytest.raises(SoqlWritesError):
        parse_select(text)


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("", "Type a SELECT query"),
        ("   \n ", "Type a SELECT query"),
        ("SELECT Id FROM Account; SELECT Id FROM Lead", "one query"),
        ("SELECT Id FROM Account WHERE Name = 'open", "quote"),
        ("SELECT Id, Name", "FROM"),
        ("SELECT FROM Account", "field"),
        ("SELECT Id FROM 1Account", "object"),
        ("SELECT Id FROM Account\x00", "control"),
        ("SELECT Id FROM Account WHERE Name = 'a' LIMIT x", "LIMIT"),
    ],
)
def test_bad_text_is_refused_without_quoting_it(text: str, words: str) -> None:
    with pytest.raises(SoqlInputError) as caught:
        parse_select(text)
    message = str(caught.value)
    assert words in message
    assert "'open" not in message


def test_a_semicolon_inside_a_value_is_allowed() -> None:
    assert parse_select("SELECT Id FROM Account WHERE Name = 'a;b'").object_name == "Account"


def test_too_long_text_is_refused() -> None:
    with pytest.raises(SoqlInputError):
        parse_select("SELECT Id FROM Account WHERE Name = '" + "x" * MAX_SOQL_CHARS + "'")  # noqa: S608


def test_fingerprint_hides_every_literal() -> None:
    one = fingerprint("SELECT Id FROM Contact WHERE Email = 'a@example.com' AND Age__c > 40")
    two = fingerprint("SELECT Id FROM Contact WHERE Email = 'b@example.com' AND Age__c > 41")
    assert one == two
    assert len(one) == 16
    assert one != fingerprint("SELECT Id FROM Lead WHERE Email = 'a@example.com'")


def test_query_hash_is_the_full_texts_sha256() -> None:
    assert query_sha256(MOCKUP) == hashlib.sha256(MOCKUP.encode("utf-8")).hexdigest()


def test_scope_says_deleted_and_archived_in_words() -> None:
    scope = QueryScope(
        object_name="Account",
        fields=("Id",),
        filtered=True,
        operation=QueryOperation.QUERY_ALL,
        expected_rows=1940,
        limit=5000,
        org_id=SOURCE_ORG,
        api_version="62.0",
    )
    assert scope.rows_text() == "about 1,940 rows"
    assert scope.calls == 2
    assert "deleted and archived" in scope.operation_text()
    unknown = scope.model_copy(update={"expected_rows": None})
    assert unknown.rows_text() == "row count not known before running"


def test_scope_counts_one_call_per_2000_rows_plus_the_count() -> None:
    scope = QueryScope(
        object_name="Account",
        fields=("Id",),
        filtered=False,
        operation=QueryOperation.QUERY,
        expected_rows=4001,
        org_id=SOURCE_ORG,
        api_version="62.0",
    )
    assert scope.calls == 4
    assert "live records" in scope.operation_text()


def test_the_row_cap_is_fifty_thousand() -> None:
    assert DEFAULT_ROW_CAP == 50_000


# -- INT-123: the Bulk gate ----------------------------------------------------------


@pytest.mark.parametrize(
    ("soql", "named"),
    [
        ("SELECT Industry, COUNT(Id) FROM Account GROUP BY Industry", "GROUP BY"),
        ("SELECT Id FROM Account LIMIT 10 OFFSET 20", "OFFSET"),
        (
            "SELECT TYPEOF What WHEN Account THEN Name END FROM Event",
            "TYPEOF",
        ),
        ("SELECT COUNT() FROM Account", "COUNT()"),
        ("SELECT MAX(AnnualRevenue) FROM Account", "MAX()"),
        ("SELECT FIELDS(STANDARD) FROM Account LIMIT 200", "FIELDS()"),
        ("SELECT Id, (SELECT Id FROM Contacts) FROM Account", "child subquery"),
    ],
)
def test_the_bulk_gate_refuses_what_bulk_cannot_run(soql: str, named: str) -> None:
    reason = bulk_refusal(soql)
    assert reason is not None
    assert named in reason
    assert "no job was created" in reason
    with pytest.raises(SoqlBulkUnsupportedError) as caught:
        check_bulk(soql)
    assert str(caught.value) == reason
    assert caught.value.code == "soql_bulk_unsupported"


def test_the_bulk_gate_names_compound_fields_it_was_told_about() -> None:
    soql = "SELECT Id, BillingAddress, Location__c FROM Account"
    assert bulk_refusal(soql) is None
    reason = bulk_refusal(soql, frozenset({"billingaddress", "location__c"}))
    assert reason is not None
    assert "address or location" in reason
    assert "BillingStreet" in reason


def test_the_bulk_gate_lets_plain_reads_through() -> None:
    for soql in (
        MOCKUP,
        "SELECT Id FROM Contact WHERE AccountId IN (SELECT Id FROM Account)",
        "SELECT Id, Account.Name FROM Contact WHERE Name = 'GROUP BY OFFSET'",
    ):
        assert bulk_refusal(soql) is None
        assert check_bulk(soql).object_name in {"Account", "Contact"}


def test_the_bulk_gate_lists_every_reason_once() -> None:
    reason = bulk_refusal("SELECT Industry, COUNT(Id) FROM Account GROUP BY Industry OFFSET 5")
    assert reason is not None
    assert reason.count("GROUP BY") == 1
    assert "OFFSET" in reason
    assert "COUNT()" in reason


def test_order_by_is_seen_and_can_be_taken_out() -> None:
    assert parse_select(MOCKUP).ordered is True
    assert parse_select("SELECT Id FROM Account").ordered is False
    assert parse_select("SELECT Id FROM Account WHERE Name = 'ORDER BY'").ordered is False
    trimmed = without_order_by(MOCKUP)
    assert "ORDER BY" not in trimmed
    assert trimmed.endswith("LIMIT 5000")
    assert parse_select(trimmed).ordered is False
    plain = "SELECT Id FROM Account"
    assert without_order_by(plain) == plain
    assert without_order_by("SELECT Id FROM Account ORDER BY Name DESC NULLS LAST") == (
        "SELECT Id FROM Account"
    )
