"""INT-005: typed errors carry a stable code and never hold an input value."""

from datetime import UTC, datetime

import pytest

from dataloaderpp.core.errors import (
    ApprovalMismatchError,
    ContractError,
    DataLoaderError,
    InvalidTransitionError,
    parse_contract,
)
from dataloaderpp.core.models import Artifact, Classification, Dataset, new_id

NOW = datetime(2026, 12, 13, 14, 0, tzinfo=UTC)
SECRETISH = "Canary Q. Personfield"


def test_parse_contract_returns_the_model() -> None:
    data = {"id": new_id("ds"), "workspace_id": new_id("ws"), "name": "Accounts", "created_at": NOW}
    dataset = parse_contract(Dataset, data)
    assert isinstance(dataset, Dataset)
    assert dataset.name == "Accounts"


def test_contract_error_holds_locations_and_types_only() -> None:
    data = {
        "id": new_id("art"),
        "dataset_id": new_id("ds"),
        "classification": SECRETISH,
        "sha256": SECRETISH,
        "schema_hash": "b" * 64,
        "row_count": SECRETISH,
        "created_at": NOW,
        SECRETISH: "x",
    }
    with pytest.raises(ContractError) as caught:
        parse_contract(Artifact, data)
    error = caught.value
    assert error.code == "contract_invalid"
    assert error.model == "Artifact"
    locations = {problem.loc for problem in error.problems}
    assert ("classification",) in locations
    assert ("sha256",) in locations
    assert ("row_count",) in locations
    assert ("<extra>",) in locations
    assert all(problem.type for problem in error.problems)
    assert SECRETISH not in str(error)
    assert SECRETISH not in repr(error.problems)
    assert error.__cause__ is None
    assert error.__suppress_context__


def test_classification_enum_is_validated() -> None:
    assert Classification("MASKED_APPROVED") is Classification.MASKED_APPROVED


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (DataLoaderError("Something failed."), "dataloader_error"),
        (ContractError("Artifact", ()), "contract_invalid"),
        (InvalidTransitionError("Draft", "Running"), "job_transition_invalid"),
        (ApprovalMismatchError("No approval for this plan."), "approval_mismatch"),
    ],
)
def test_every_error_has_a_stable_code(error: DataLoaderError, code: str) -> None:
    assert error.code == code
    assert isinstance(error, DataLoaderError)
    assert error.message == str(error)
