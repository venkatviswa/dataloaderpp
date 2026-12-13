"""INT-028: lookup check codes, readiness and batch limits (VAL-04)."""

import pytest

from dataloaderpp.core.lookups import (
    LOOKUP_CHECKS,
    MAX_BATCH_CHARS,
    MAX_BATCH_VALUES,
    LookupReport,
    batches,
    lookup_readiness,
)
from dataloaderpp.core.mapping import Readiness
from dataloaderpp.core.preflight import CheckCount


def test_every_code_has_a_readiness() -> None:
    assert set(LOOKUP_CHECKS) == {
        "lookup_not_a_reference",
        "lookup_object_not_allowed",
        "lookup_key_invalid",
        "lookup_bad_id",
        "lookup_wrong_object",
        "lookup_not_found",
        "lookup_ambiguous",
        "lookup_unchecked",
    }
    assert {code for code, state in LOOKUP_CHECKS.items() if state is not Readiness.BLOCKED} == {
        "lookup_unchecked"
    }
    assert LOOKUP_CHECKS["lookup_unchecked"] is Readiness.UNKNOWN


def _count(code: str, rows: int = 1) -> CheckCount:
    return CheckCount(code=code, field="AccountId", readiness=LOOKUP_CHECKS[code], rows=rows)


@pytest.mark.parametrize(
    ("counts", "expected"),
    [
        ((), Readiness.PASS_LOCAL),
        ((_count("lookup_unchecked"),), Readiness.UNKNOWN),
        ((_count("lookup_unchecked"), _count("lookup_not_found")), Readiness.BLOCKED),
        ((_count("lookup_not_found", rows=0),), Readiness.PASS_LOCAL),
    ],
)
def test_readiness_is_the_worst_count(counts: tuple[CheckCount, ...], expected: Readiness) -> None:
    assert lookup_readiness(counts) is expected


def test_batches_keep_order_and_limits() -> None:
    values = [f"v{n:04d}" for n in range(450)]
    cut = batches(values)
    assert [len(batch) for batch in cut] == [MAX_BATCH_VALUES, MAX_BATCH_VALUES, 50]
    assert [v for batch in cut for v in batch] == values


def test_batches_respect_the_character_limit() -> None:
    values = ["x" * 100] * 150
    cut = batches(values)
    assert all(sum(map(len, batch)) <= MAX_BATCH_CHARS for batch in cut)
    assert [len(batch) for batch in cut] == [80, 70]


def test_a_value_longer_than_the_limit_is_its_own_batch() -> None:
    long = "y" * (MAX_BATCH_CHARS + 1)
    assert batches(["a", long, "b"]) == [["a"], [long], ["b"]]


def test_no_values_no_batches() -> None:
    assert batches([]) == []


def test_report_defaults() -> None:
    report = LookupReport(readiness=Readiness.PASS_LOCAL)
    assert (report.rows, report.queries, report.counts) == (0, 0, ())
