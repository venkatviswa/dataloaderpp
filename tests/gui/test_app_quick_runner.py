"""INT-066: the desktop's Quick Load page gets a runner. The runner sends the started job
through the same send service as `dlpp run`: it reads the plan and its mapping, signs in to
the plan's target, rebuilds the plan request from that sign-in for the final checks,
describes the mapped object and sends. Nothing here reaches Salesforce."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import dataloaderpp.bootstrap as bootstrap
from dataloaderpp.bootstrap import load_services, offline_services
from dataloaderpp.core.reconcile import ReconcileInputError
from dataloaderpp.ui import app


@dataclass
class FakeSender:
    calls: list[tuple[str, Any]] = field(default_factory=list)

    def plan_of(self, workspace_id: str, job_id: str, *, active_client: str | None) -> Any:
        self.calls.append(("plan_of", (workspace_id, job_id, active_client)))
        return SimpleNamespace(target_environment_id="env_target")

    def mapping_of(self, workspace_id: str, plan: Any, *, active_client: str | None) -> Any:
        self.calls.append(("mapping_of", (workspace_id, active_client)))
        return SimpleNamespace(object="Account")

    def send(
        self,
        workspace_id: str,
        job_id: str,
        describe: Any,
        sinks: Any,
        *,
        current: Any,
        active_client: str | None,
    ) -> Any:
        self.calls.append(("send", (workspace_id, job_id, describe, sinks, current, active_client)))
        return SimpleNamespace(
            line=lambda: "2 rows by REST Collections: 2 saved, 0 failed.", failed=0
        )


def test_quick_load_page_has_a_runner(tmp_path: Path) -> None:
    environ = {"DLPP_DATA_DIR": str(tmp_path / "data")}
    with offline_services(environ) as services, load_services(environ) as loads:
        presenter = app.quick_load(environ, services, loads)
    assert presenter.has_runner


def test_runner_sends_the_job_to_the_plans_target(monkeypatch: pytest.MonkeyPatch) -> None:
    sender = FakeSender()
    opened: list[str] = []
    described: list[str] = []
    writes = object()

    @contextmanager
    def fake_loads(environ: Mapping[str, str]) -> Iterator[Any]:
        yield SimpleNamespace(sender=sender)

    def fake_open(environ: Mapping[str, str], environment_id: str) -> Any:
        opened.append(environment_id)

        def describe(name: str) -> str:
            described.append(name)
            return f"describe:{name}"

        reads = SimpleNamespace(
            schema=SimpleNamespace(describe=describe),
            identity=SimpleNamespace(org_id="00D000000000001AAA"),
            binding=SimpleNamespace(id="bind_1", profile_id="prof_1", api_version="66.0"),
        )
        return SimpleNamespace(reads=reads, writes=writes)

    rebuilt: list[dict[str, Any]] = []
    current = object()

    def fake_request_now(plan: Any, **now: Any) -> Any:
        rebuilt.append(now)
        return current

    monkeypatch.setattr(app, "load_services", fake_loads)
    monkeypatch.setattr(app, "open_connected_load", fake_open)
    monkeypatch.setattr(app, "request_now", fake_request_now)
    job = SimpleNamespace(header=SimpleNamespace(id="job_" + "a" * 32))

    line = app.load_runner({})("ws_1", job, active_client=None)  # type: ignore[arg-type]

    assert line == "2 rows by REST Collections: 2 saved, 0 failed."
    assert opened == ["env_target"]
    assert described == ["Account"]
    assert [name for name, _ in sender.calls] == ["plan_of", "mapping_of", "send"]
    send_args = sender.calls[-1][1]
    assert send_args == ("ws_1", "job_" + "a" * 32, "describe:Account", writes, current, None)
    assert rebuilt == [
        {
            "org_id": "00D000000000001AAA",
            "binding_id": "bind_1",
            "profile_id": "prof_1",
            "api_version": "66.0",
        }
    ]


# INT-071: the Jobs page's uploads port


@dataclass
class FakeRebuilder:
    calls: list[tuple[str, Any]] = field(default_factory=list)

    def plan_of(self, workspace_id: str, job_id: str, *, active_client: str | None) -> Any:
        self.calls.append(("plan_of", (workspace_id, job_id, active_client)))
        return SimpleNamespace(target_environment_id="env_target")

    def rebuild_bulk(
        self, workspace_id: str, job_id: str, describe_of: Any, *, active_client: str | None
    ) -> Any:
        self.calls.append(("rebuild_bulk", (workspace_id, job_id, describe_of("Account"))))
        return ("target", "upload")


def test_bulk_uploads_describe_from_the_schema_saved_for_the_plans_target(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sender = FakeRebuilder()
    looked: list[str] = []

    def fake_cached(environ: Mapping[str, str], environment_id: str) -> Any:
        looked.append(environment_id)
        return SimpleNamespace(describe=lambda name: f"cached:{name}")

    monkeypatch.setattr(bootstrap, "cached_schema", fake_cached)
    port = bootstrap.BulkUploads({}, sender)  # type: ignore[arg-type]

    rebuilt = port.rebuild_bulk("ws_1", "job_1", active_client="cli_1")

    assert rebuilt == ("target", "upload")
    assert looked == ["env_target"]
    assert sender.calls == [
        ("plan_of", ("ws_1", "job_1", "cli_1")),
        ("rebuild_bulk", ("ws_1", "job_1", "cached:Account")),
    ]


def test_bulk_uploads_refuse_when_the_environment_was_never_bound(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(bootstrap, "cached_schema", lambda environ, environment_id: None)
    port = bootstrap.BulkUploads({}, FakeRebuilder())  # type: ignore[arg-type]
    with pytest.raises(ReconcileInputError) as raised:
        port.rebuild_bulk("ws_1", "job_1", active_client=None)
    assert str(raised.value) == bootstrap.NO_SAVED_SCHEMA


def test_a_failed_run_names_its_top_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """INT-098: the runner's line ends with the top error and field when rows failed."""
    from dataloaderpp.core.load_settings import Adapter
    from dataloaderpp.core.reconcile import ErrorGroup

    asked: list[tuple[str, str]] = []

    class FailingSender(FakeSender):
        def send(self, *args: Any, **kwargs: Any) -> Any:
            super().send(*args, **kwargs)
            return SimpleNamespace(
                line=lambda: "100 rows by REST Collections: 0 saved, 100 failed.",
                failed=100,
                adapter=Adapter.COLLECTIONS,
            )

    def errors(workspace_id: str, job_id: str, **_: Any) -> tuple[ErrorGroup, ...]:
        asked.append((workspace_id, job_id))
        return (
            ErrorGroup(
                field="BillingState", code="FIELD_INTEGRITY_EXCEPTION", rows=100, first_rows=(1,)
            ),
        )

    @contextmanager
    def fake_loads(environ: Mapping[str, str]) -> Iterator[Any]:
        yield SimpleNamespace(sender=FailingSender(), reconciler=SimpleNamespace(errors=errors))

    reads = SimpleNamespace(
        schema=SimpleNamespace(describe=lambda name: name),
        identity=SimpleNamespace(org_id="00D000000000001AAA"),
        binding=SimpleNamespace(id="bind_1", profile_id="prof_1", api_version="66.0"),
    )
    monkeypatch.setattr(app, "load_services", fake_loads)
    monkeypatch.setattr(
        app, "open_connected_load", lambda environ, env: SimpleNamespace(reads=reads, writes=None)
    )
    monkeypatch.setattr(app, "request_now", lambda plan, **now: object())
    job = SimpleNamespace(header=SimpleNamespace(id="job_" + "b" * 32))

    line = app.load_runner({})("ws_1", job, active_client=None)  # type: ignore[arg-type]

    assert line == (
        "100 rows by REST Collections: 0 saved, 100 failed. "
        "All 100 failed with FIELD_INTEGRITY_EXCEPTION on BillingState. "
        "Review errors in Job history shows each row."
    )
    assert asked == [("ws_1", "job_" + "b" * 32)]
