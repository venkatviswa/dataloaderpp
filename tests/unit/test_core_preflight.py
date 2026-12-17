"""INT-027: preflight contracts."""

import pytest

from dataloaderpp.core.errors import ContractError, parse_contract
from dataloaderpp.core.mapping import MappingReport, Readiness
from dataloaderpp.core.preflight import (
    ROW_CHECKS,
    CheckCount,
    PreflightOptions,
    RowState,
    combined_readiness,
    row_state,
)
from dataloaderpp.core.schema import RecordTypePicklists


def _count(code: str, readiness: Readiness) -> CheckCount:
    return CheckCount(code=code, field="Name", readiness=readiness, rows=1)


def test_every_check_has_a_readiness_and_none_is_unknown() -> None:
    assert len(ROW_CHECKS) == 25
    assert set(ROW_CHECKS.values()) == {Readiness.BLOCKED, Readiness.WARNING}
    warnings = {code for code, state in ROW_CHECKS.items() if state is Readiness.WARNING}
    assert warnings == {"too_many_decimals", "picklist_value_unlisted", "dependent_value_unlisted"}


@pytest.mark.parametrize(
    ("mapping", "counts", "expected"),
    [
        (Readiness.PASS_LOCAL, (), Readiness.PASS_LOCAL),
        (
            Readiness.PASS_LOCAL,
            (_count("too_many_decimals", Readiness.WARNING),),
            Readiness.WARNING,
        ),
        (Readiness.UNKNOWN, (_count("too_many_decimals", Readiness.WARNING),), Readiness.UNKNOWN),
        (Readiness.WARNING, (_count("too_long", Readiness.BLOCKED),), Readiness.BLOCKED),
        (Readiness.BLOCKED, (), Readiness.BLOCKED),
    ],
)
def test_combined_readiness(
    mapping: Readiness, counts: tuple[CheckCount, ...], expected: Readiness
) -> None:
    assert combined_readiness(MappingReport(readiness=mapping), counts) is expected


def test_row_state() -> None:
    assert row_state([]) is RowState.READY
    assert row_state([Readiness.WARNING]) is RowState.WARNING
    assert row_state([Readiness.WARNING, Readiness.BLOCKED]) is RowState.BLOCKED


def test_options_refuse_bad_ids_and_repeated_record_types() -> None:
    with pytest.raises(ContractError):
        parse_contract(PreflightOptions, {"default_record_type": "not-an-id"})
    picklists = RecordTypePicklists(
        object_name="Account", record_type_id="012Dn0000000SynAAA", fields={}
    )
    same = RecordTypePicklists(object_name="Account", record_type_id="012Dn0000000Syn", fields={})
    with pytest.raises(ContractError):
        parse_contract(
            PreflightOptions,
            {"record_types": [picklists.model_dump(), same.model_dump()]},
        )
    assert PreflightOptions(record_types=(picklists,)).record_types[0] == picklists
