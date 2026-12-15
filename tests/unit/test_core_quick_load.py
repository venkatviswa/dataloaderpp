"""INT-044: what Quick Load itself decides: the operations and files it offers, the context
every step shows and the codes its refusals carry (QL-01, QL-02)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import PurePath

import pytest

from dataloaderpp.cli.exit_codes import EXIT_FOR_ERROR, ExitCode
from dataloaderpp.core.models import Operation
from dataloaderpp.core.quick_load import (
    QUICK_OPERATIONS,
    BoundOrg,
    QuickContext,
    QuickLoadNeedsWorkbenchError,
    QuickLoadNotReadyError,
    QuickLoadStrictPrivacyError,
    QuickLoadUnknownNotAcceptedError,
    Step,
    UpsertKeyError,
    require_file,
    require_operation,
)
from dataloaderpp.core.registry import ExpectedType


def test_quick_load_offers_insert_update_and_upsert_only() -> None:
    assert {Operation.INSERT, Operation.UPDATE, Operation.UPSERT} == QUICK_OPERATIONS
    for operation in QUICK_OPERATIONS:
        require_operation(operation)
    with pytest.raises(QuickLoadNeedsWorkbenchError) as raised:
        require_operation(Operation.DELETE)
    assert "workbench" in str(raised.value)


@pytest.mark.parametrize(("name", "suffix"), [("a.csv", ".csv"), ("B.XLSX", ".xlsx")])
def test_csv_and_xlsx_are_the_files_it_takes(name: str, suffix: str) -> None:
    assert require_file(PurePath(name)) == suffix


@pytest.mark.parametrize("name", ["a.parquet", "a.xls", "a.tsv", "a"])
def test_other_files_go_to_the_workbench(name: str) -> None:
    with pytest.raises(QuickLoadNeedsWorkbenchError):
        require_file(PurePath(name))


def test_the_five_steps_are_in_order() -> None:
    assert [step.value for step in Step] == ["target", "file", "map", "check", "run"]


def test_a_production_target_says_read_only() -> None:
    context = QuickContext("Acme", "Acme Corp", "Acme Prod", ExpectedType.PRODUCTION, True)
    assert context.type_text == "Production · read-only"
    assert context.text == (
        "Acme / Acme Corp / Acme Prod · Production · read-only · "
        "Org ID not verified yet: sign in to check it"
    )


def test_an_org_is_marked_verified_only_with_a_verified_binding() -> None:
    seen = QuickContext("A", "B", "C", ExpectedType.DEVELOPER, False, "00D5g00000QLOAD")
    assert seen.org_text == "Org 00D5g00000QLOAD"
    checked = QuickContext("A", "B", "C", ExpectedType.DEVELOPER, False, "00D5g00000QLOAD", True)
    assert checked.org_text == "Org 00D5g00000QLOAD ✓ Verified"
    assert seen.type_text == "Developer Edition"


def test_a_bound_org_carries_its_binding() -> None:
    bound = BoundOrg(
        "00D5g00000QLOAD", "bind_1", "prof_1", "66.0", datetime(2026, 12, 15, tzinfo=UTC)
    )
    assert bound.api_version == "66.0"


def test_every_refusal_has_an_exit_code() -> None:
    assert EXIT_FOR_ERROR[QuickLoadNeedsWorkbenchError.code] is ExitCode.REFUSED
    assert EXIT_FOR_ERROR[QuickLoadStrictPrivacyError.code] is ExitCode.PRIVACY_GATE_BLOCKED
    assert EXIT_FOR_ERROR[QuickLoadNotReadyError.code] is ExitCode.VALIDATION_BLOCKED
    assert EXIT_FOR_ERROR[UpsertKeyError.code] is ExitCode.REFUSED
    assert EXIT_FOR_ERROR[QuickLoadUnknownNotAcceptedError.code] is ExitCode.VALIDATION_BLOCKED


def test_an_unknown_refusal_keeps_what_is_unknown() -> None:
    error = QuickLoadUnknownNotAcceptedError(("one",))
    assert error.unknowns == ("one",)
    assert "1 result(s)" in str(error)


def test_a_not_ready_refusal_keeps_its_reasons() -> None:
    error = QuickLoadNotReadyError(("one", "two"))
    assert error.reasons == ("one", "two")
    assert "2 thing(s)" in str(error)
