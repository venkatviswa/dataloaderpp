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

from dataloaderpp.bootstrap import load_services, offline_services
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
        return SimpleNamespace(line=lambda: "2 rows by REST Collections: 2 saved, 0 failed.")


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
