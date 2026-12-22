"""INT-066: a job's run lock refuses a second holder in this process or another, goes when
its holder ends, and keeps its file owner-only inside the workspace folder."""

from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from dataloaderpp.core.journal import JobRunningError
from dataloaderpp.core.models import new_id
from dataloaderpp.infrastructure.workspace import FileRunLocks
from dataloaderpp.infrastructure.workspace.run_lock import LOCKS, any_held

HOLD = textwrap.dedent(
    """
    import sys
    from dataloaderpp.infrastructure.workspace import FileRunLocks

    with FileRunLocks().hold(sys.argv[1], sys.argv[2]):
        print("held", flush=True)
        sys.stdin.readline()
    """
)


def test_a_held_lock_refuses_a_second_holder(tmp_path: Path) -> None:
    locks, job = FileRunLocks(), new_id("job")
    assert not locks.held(str(tmp_path), job)
    with locks.hold(str(tmp_path), job):
        assert locks.held(str(tmp_path), job)
        with pytest.raises(JobRunningError), locks.hold(str(tmp_path), job):
            pass
    assert not locks.held(str(tmp_path), job)
    with locks.hold(str(tmp_path), job):
        pass


def test_two_jobs_lock_apart(tmp_path: Path) -> None:
    locks = FileRunLocks()
    with locks.hold(str(tmp_path), new_id("job")):
        assert not locks.held(str(tmp_path), new_id("job"))


def test_a_lock_held_in_another_process_is_seen_and_goes_with_it(tmp_path: Path) -> None:
    locks, job = FileRunLocks(), new_id("job")
    with subprocess.Popen(  # noqa: S603 - this interpreter and a fixed script
        [sys.executable, "-c", HOLD, str(tmp_path), job],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as child:
        assert child.stdin is not None
        assert child.stdout is not None
        try:
            assert child.stdout.readline().strip() == "held"
            assert locks.held(str(tmp_path), job)
            assert any_held(str(tmp_path))
            with pytest.raises(JobRunningError), locks.hold(str(tmp_path), job):
                pass
        finally:
            child.stdin.write("\n")
            child.stdin.flush()
            child.wait(30)
    assert not locks.held(str(tmp_path), job)
    assert not any_held(str(tmp_path))


def test_the_lock_file_is_owner_only_in_the_workspace(tmp_path: Path) -> None:
    locks, job = FileRunLocks(), new_id("job")
    with locks.hold(str(tmp_path), job):
        path = tmp_path / LOCKS / f"{job}.lock"
        assert path.is_file()
        if sys.platform != "win32":
            assert path.stat().st_mode & 0o777 == 0o600
            assert path.parent.stat().st_mode & 0o777 == 0o700
    assert [child.name for child in tmp_path.iterdir()] == [LOCKS]


@pytest.mark.parametrize("job_id", ["../escape", "job_x", "", "job_" + "0" * 31 + "/"])
def test_a_job_id_that_is_not_one_is_refused(tmp_path: Path, job_id: str) -> None:
    with pytest.raises(ValueError, match="Not a job ID"):
        FileRunLocks().held(str(tmp_path), job_id)
