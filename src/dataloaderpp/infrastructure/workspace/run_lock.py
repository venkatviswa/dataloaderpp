"""Run locks (INT-066): one lock file per job while a run sends it.

The lock is the operating system's own lock on an owner-only file in the workspace's
``locks/`` folder: ``fcntl.flock`` on macOS and Linux, ``msvcrt.locking`` on Windows. Both
are held per open file, so a second run refuses whether it is in another process (a
`dlpp run` in a terminal) or in this one (the window). The operating system drops the lock
when its holder ends, so a crash never leaves a job locked; the file itself may stay, and
an unlocked file means nothing.

The job ID is checked before it becomes a file name, so a lock can never point outside the
folder.
"""

from __future__ import annotations

import contextlib
import os
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Final

from dataloaderpp.core.journal import JobRunningError

LOCKS: Final = "locks"
_JOB_ID: Final = re.compile(r"job_[0-9a-f]{32}")
_POSIX: Final = sys.platform != "win32"


def _path(folder: str, job_id: str) -> Path:
    if _JOB_ID.fullmatch(job_id) is None:
        msg = "Not a job ID."
        raise ValueError(msg)
    return Path(folder) / LOCKS / f"{job_id}.lock"


def _open(path: Path) -> int:
    path.parent.mkdir(mode=0o700, exist_ok=True)
    if _POSIX:
        path.parent.chmod(0o700)
    return os.open(path, os.O_CREAT | os.O_RDWR, 0o600)


if sys.platform == "win32":
    import msvcrt

    def _try_lock(handle: int) -> bool:
        try:
            msvcrt.locking(handle, msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True

    def _unlock(handle: int) -> None:
        os.lseek(handle, 0, os.SEEK_SET)
        msvcrt.locking(handle, msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _try_lock(handle: int) -> bool:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        return True

    def _unlock(handle: int) -> None:
        fcntl.flock(handle, fcntl.LOCK_UN)


class FileRunLocks:
    """``RunLocks`` over lock files in each workspace folder."""

    @contextlib.contextmanager
    def hold(self, folder: str, job_id: str) -> Iterator[None]:
        handle = _open(_path(folder, job_id))
        try:
            if not _try_lock(handle):
                raise JobRunningError
            try:
                yield
            finally:
                _unlock(handle)
        finally:
            os.close(handle)

    def held(self, folder: str, job_id: str) -> bool:
        path = _path(folder, job_id)
        if not path.is_file():
            return False
        handle = _open(path)
        try:
            if not _try_lock(handle):
                return True
            _unlock(handle)
            return False
        finally:
            os.close(handle)


def any_held(folder: str) -> bool:
    """Whether a run in any process holds one of the workspace's run locks now. Used to
    leave ``tmp/`` alone while a run streams files into it."""
    locks = Path(folder) / LOCKS
    if not locks.is_dir():
        return False
    for path in locks.iterdir():
        if path.is_symlink() or not path.is_file() or path.suffix != ".lock":
            continue
        if _JOB_ID.fullmatch(path.stem) is None:
            continue
        handle = os.open(path, os.O_RDWR)
        try:
            if not _try_lock(handle):
                return True
            _unlock(handle)
        finally:
            os.close(handle)
    return False


__all__ = ["LOCKS", "FileRunLocks", "any_held"]
