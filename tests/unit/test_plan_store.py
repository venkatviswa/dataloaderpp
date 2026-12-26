"""INT-033: plans and approvals in a workspace's state.sqlite (schema 9). Rows are never
deleted or updated, and a plan whose stored hash no longer matches is refused."""

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from dataloaderpp.core.models import Approval, ApprovalMethod, ExecutionPlan, Operation, new_id
from dataloaderpp.core.plans import PlanIntegrityError, PlanNotFoundError
from dataloaderpp.core.registry import new_client_id, new_environment_id
from dataloaderpp.core.workspace import WorkspaceState, new_workspace_id
from dataloaderpp.infrastructure.workspace import (
    STATE_FILE,
    STATE_SCHEMA_VERSION,
    FileWorkspaceStore,
)

NOW = datetime(2026, 12, 13, 14, 0, tzinfo=UTC)


def _plan(created_at: datetime = NOW, **changes: object) -> ExecutionPlan:
    fields: dict[str, object] = {
        "id": new_id("plan"),
        "artifact_id": new_id("art"),
        "artifact_sha256": "a" * 64,
        "mapping_sha256": "b" * 64,
        "target_org_id": "00D5g00000ABCDE",
        "target_environment_id": new_environment_id(),
        "target_binding_id": new_id("bind"),
        "target_profile_id": new_id("prof"),
        "operation": Operation.UPSERT,
        "api_version": "66.0",
        "settings": {"batch_size": "200", "time_zone": "UTC"},
        "translation_version": "xref-2",
        "created_at": created_at,
    }
    fields.update(changes)
    return ExecutionPlan.model_validate(fields)


def _approval(plan: ExecutionPlan, at: datetime = NOW) -> Approval:
    return Approval(
        id=new_id("apr"),
        plan_id=plan.id,
        plan_hash=plan.plan_hash,
        approved_by="venkat",
        method=ApprovalMethod.TERMINAL,
        approved_at=at,
    )


@pytest.fixture
def folder(tmp_path: Path) -> str:
    store = FileWorkspaceStore(tmp_path / "data")
    state = WorkspaceState(
        workspace_id=new_workspace_id(),
        client_id=new_client_id(),
        schema_version=STATE_SCHEMA_VERSION,
    )
    path = store.default_folder(state.client_id, state.workspace_id)
    store.create(path, state)
    return path


@pytest.fixture
def store(tmp_path: Path) -> FileWorkspaceStore:
    return FileWorkspaceStore(tmp_path / "data")


def test_schema_9_adds_plans_and_approvals(store: FileWorkspaceStore, folder: str) -> None:
    assert STATE_SCHEMA_VERSION >= 9
    store.list_plans(folder)
    with closing(sqlite3.connect(Path(folder) / STATE_FILE)) as raw:
        plans = [row[1] for row in raw.execute("PRAGMA table_info(plans)")]
        approvals = [row[1] for row in raw.execute("PRAGMA table_info(approvals)")]
    assert plans == ["id", "plan_hash", "plan_json", "created_at"]
    assert approvals == [
        "id",
        "plan_id",
        "plan_hash",
        "approved_by",
        "method",
        "approved_at",
        "production_acknowledged",
    ]


def test_plan_round_trip(store: FileWorkspaceStore, folder: str) -> None:
    plan = _plan()
    store.record_plan(folder, plan)
    assert store.get_plan(folder, plan.id) == plan
    assert store.get_plan(folder, new_id("plan")) is None


def test_plans_listed_oldest_first(store: FileWorkspaceStore, folder: str) -> None:
    later = _plan(NOW + timedelta(minutes=5))
    earlier = _plan(NOW)
    store.record_plan(folder, later)
    store.record_plan(folder, earlier)
    assert store.list_plans(folder) == [earlier, later]


def test_approvals_by_plan(store: FileWorkspaceStore, folder: str) -> None:
    one, two = _plan(), _plan()
    store.record_plan(folder, one)
    store.record_plan(folder, two)
    first = _approval(one, NOW + timedelta(minutes=1))
    second = _approval(one, NOW + timedelta(minutes=2))
    store.record_approval(folder, second)
    store.record_approval(folder, first)
    store.record_approval(folder, _approval(two))
    assert store.list_approvals(folder, one.id) == [first, second]
    assert store.list_approvals(folder, new_id("plan")) == []


def test_approval_needs_a_stored_plan(store: FileWorkspaceStore, folder: str) -> None:
    with pytest.raises(PlanNotFoundError):
        store.record_approval(folder, _approval(_plan()))
    assert store.list_plans(folder) == []


def test_a_plan_id_is_written_once(store: FileWorkspaceStore, folder: str) -> None:
    plan = _plan()
    store.record_plan(folder, plan)
    with pytest.raises(sqlite3.IntegrityError):
        store.record_plan(folder, plan)


@pytest.mark.parametrize(
    "statement",
    [
        "DELETE FROM plans",
        "UPDATE plans SET plan_hash = 'x'",
        "DELETE FROM approvals",
        "UPDATE approvals SET plan_hash = 'x'",
    ],
)
def test_rows_never_deleted_or_updated(
    store: FileWorkspaceStore, folder: str, statement: str
) -> None:
    plan = _plan()
    store.record_plan(folder, plan)
    store.record_approval(folder, _approval(plan))
    with (
        closing(sqlite3.connect(Path(folder) / STATE_FILE)) as raw,
        pytest.raises(sqlite3.DatabaseError),
    ):
        raw.execute(statement)
    assert store.get_plan(folder, plan.id) == plan
    assert len(store.list_approvals(folder, plan.id)) == 1


def test_an_edited_plan_file_is_refused(store: FileWorkspaceStore, folder: str) -> None:
    """Someone who edits state.sqlite by hand around the triggers gets an integrity error,
    not a plan whose hash no longer matches what was approved."""
    plan = _plan()
    store.record_plan(folder, plan)
    with closing(sqlite3.connect(Path(folder) / STATE_FILE)) as raw:
        raw.execute("DROP TRIGGER plans_never_updated")
        raw.execute("UPDATE plans SET plan_json = replace(plan_json, '\"200\"', '\"2000\"')")
        raw.commit()
    with pytest.raises(PlanIntegrityError):
        store.get_plan(folder, plan.id)
    with pytest.raises(PlanIntegrityError):
        store.list_plans(folder)


def test_stored_plan_is_just_the_plan_contract(store: FileWorkspaceStore, folder: str) -> None:
    """The row holds the plan's own fields (IDs, hashes, setting names and values, times)
    and nothing else: no file name, column name or record value can reach it."""
    plan = _plan()
    store.record_plan(folder, plan)
    with closing(sqlite3.connect(Path(folder) / STATE_FILE)) as raw:
        (text,) = raw.execute("SELECT plan_json FROM plans").fetchone()
    assert set(json.loads(text)) == set(ExecutionPlan.model_fields)


def test_an_unreadable_plan_row_is_refused(store: FileWorkspaceStore, folder: str) -> None:
    plan = _plan()
    store.record_plan(folder, plan)
    with closing(sqlite3.connect(Path(folder) / STATE_FILE)) as raw:
        raw.execute("DROP TRIGGER plans_never_updated")
        raw.execute("UPDATE plans SET plan_json = '{\"id\": 1}'")
        raw.commit()
    with pytest.raises(PlanIntegrityError):
        store.get_plan(folder, plan.id)
