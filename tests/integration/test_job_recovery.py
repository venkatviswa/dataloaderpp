"""INT-036, T-09: a process that is killed partway through a load leaves a journal that a
new process recovers from. A job killed in Submitting becomes Unknown and is never sent
again; a job killed while Running keeps its remote handle so monitoring can resume."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.jobs import JobService
from dataloaderpp.application.plans import PlanService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.journal import JobAlreadySubmittedError, JobReason, RecoveryAction
from dataloaderpp.core.models import JobState
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.workspace import FileWorkspaceStore
from tests.plan_setup import Clock, Volume

REPO = Path(__file__).resolve().parents[2]

# Runs in a child process: plans, approves and starts a job, writes its IDs, then stops
# with os._exit, which skips every finally block, atexit hook and close.
WORKER = """
import json
import os
import sys
from pathlib import Path

from dataloaderpp.application.jobs import JobService
from dataloaderpp.core.journal import JobApi
from tests.plan_setup import PlanSetup

tmp, stage = Path(sys.argv[1]), sys.argv[2]
setup = PlanSetup(tmp)
plan = setup.create()
setup.approve(plan)
jobs = JobService(setup.workspaces, setup.plans, setup.files, now=setup.clock)
scope = {"active_client": setup.client.id}
job = jobs.start(setup.workspace.id, plan.id, setup.request(), JobApi.BULK_INGEST, **scope)
job_id = job.header.id
ids = {"workspace": setup.workspace.id, "client": setup.client.id, "job": job_id}
(tmp / "ids.json").write_text(json.dumps(ids))
jobs.begin_submit(setup.workspace.id, job_id, **scope)
if stage == "running":
    jobs.submitted(setup.workspace.id, job_id, "7505g00000ABCDEFAAA", **scope)
os._exit(137)
"""


def _kill_during(tmp_path: Path, stage: str) -> dict[str, str]:
    done = subprocess.run(  # noqa: S603 - fixed argv: this interpreter and a test script
        [sys.executable, "-c", WORKER, str(tmp_path), stage],
        cwd=REPO,
        env=os.environ | {"PYTHONPATH": str(REPO)},
        capture_output=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 137, done.stderr.decode(errors="replace")[-2000:]
    return json.loads((tmp_path / "ids.json").read_text())


def _fresh(tmp_path: Path) -> tuple[JobService, SqliteRegistry]:
    clock = Clock()
    registry_store = SqliteRegistry.open(tmp_path / "data" / "registry.sqlite")
    registry = RegistryService(registry_store, now=clock)
    files = FileWorkspaceStore(tmp_path / "data")
    workspaces = WorkspaceService(registry_store, registry, files, Volume(), now=clock)
    plans = PlanService(workspaces, registry, files, now=clock)
    return JobService(workspaces, plans, files, now=clock), registry_store


def test_killed_while_submitting_recovers_as_unknown_and_never_resubmits(tmp_path: Path) -> None:
    ids = _kill_during(tmp_path, "submitting")
    jobs, registry_store = _fresh(tmp_path)
    try:
        scope = {"active_client": ids["client"]}
        before = jobs.get(ids["workspace"], ids["job"], **scope)
        assert before.job.state is JobState.SUBMITTING
        items = jobs.recover(ids["workspace"], **scope)
        assert [(i.job.id, i.action) for i in items] == [(ids["job"], RecoveryAction.RECONCILE)]
        after = jobs.get(ids["workspace"], ids["job"], **scope)
        assert after.job.state is JobState.UNKNOWN
        assert after.last.reason is JobReason.INTERRUPTED
        with pytest.raises(JobAlreadySubmittedError):
            jobs.begin_submit(ids["workspace"], ids["job"], **scope)
    finally:
        registry_store.close()


def test_killed_while_running_resumes_monitoring_with_its_handle(tmp_path: Path) -> None:
    ids = _kill_during(tmp_path, "running")
    jobs, registry_store = _fresh(tmp_path)
    try:
        scope = {"active_client": ids["client"]}
        items = jobs.recover(ids["workspace"], **scope)
        assert len(items) == 1
        assert items[0].action is RecoveryAction.RESUME_MONITORING
        assert items[0].job.state is JobState.RUNNING
        assert items[0].job.remote_job_id == "7505g00000ABCDEFAAA"
        with pytest.raises(JobAlreadySubmittedError):
            jobs.begin_submit(ids["workspace"], ids["job"], **scope)
    finally:
        registry_store.close()
