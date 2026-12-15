"""One background job at a time, and questions from it to the person (INT-023, GUI-04).

A sign-in waits on the browser and every Salesforce call waits on the network, so none of
them may run on the window's thread. ``Worker`` runs one job on a plain thread and hands its
outcome back through a queued signal. A job that needs an answer from the person (confirm
the org before a first binding, paste the address the browser ended on) calls ``ask``: the
question runs on the window's thread and the job waits for the answer. When the window
closes, ``shutdown`` makes every waiting question return its default (a no), so a job never
hangs on a dialog that is gone.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Final

from PySide6.QtCore import QObject, QThread, Signal

#: How long ``shutdown`` waits for a job to notice it is unwanted.
JOIN_SECONDS: Final = 5.0
#: How often a waiting question checks whether the window went away.
_POLL_SECONDS: Final = 0.1


@dataclass(slots=True)
class _Question:
    ask: Callable[[], object]
    default: object
    answer: object = None
    answered: threading.Event = field(default_factory=threading.Event)


class Worker(QObject):
    """Runs one job off the window's thread; ``done`` and ``failed`` arrive on it."""

    done = Signal(object)
    failed = Signal(object)
    _asked = Signal(object)

    def __init__(self, name: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._name = name
        self._thread: threading.Thread | None = None
        self._closing = threading.Event()
        self._asked.connect(self._answer)

    @property
    def busy(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def closing(self) -> bool:
        return self._closing.is_set()

    def start(self, job: Callable[[], object]) -> bool:
        """Start ``job``; False (and nothing started) while another job runs."""
        if self.busy or self._closing.is_set():
            return False
        done, failed = self.done, self.failed

        def run() -> None:
            try:
                outcome = job()
            except BaseException as error:  # noqa: BLE001 - worded on the window's thread
                failed.emit(error)
                return
            done.emit(outcome)

        self._thread = threading.Thread(target=run, name=self._name, daemon=True)
        self._thread.start()
        return True

    def ask[T](self, question: Callable[[], T], default: T) -> T:
        """Ask the person from the job: ``question`` runs on the window's thread and its
        answer comes back. On the window's thread it simply runs; once the window closes it
        returns ``default`` without asking."""
        if self._closing.is_set():
            return default
        if QThread.currentThread() is self.thread():
            return question()
        pending = _Question(question, default)
        self._asked.emit(pending)
        while not pending.answered.wait(_POLL_SECONDS):
            if self._closing.is_set():
                return default
        return pending.answer  # type: ignore[return-value]

    def _answer(self, pending: object) -> None:
        if not isinstance(pending, _Question):
            return
        try:
            pending.answer = pending.default if self._closing.is_set() else pending.ask()
        except Exception:  # noqa: BLE001 - a failed question is a no
            pending.answer = pending.default
        pending.answered.set()

    def finish(self) -> None:
        """Join the finished job's thread (called from ``done`` or ``failed``)."""
        thread = self._thread
        if thread is not None:
            thread.join(JOIN_SECONDS)
        self._thread = None

    def shutdown(self) -> None:
        """Answer every waiting question with its default and wait briefly for the job."""
        self._closing.set()
        self.finish()


__all__ = ["JOIN_SECONDS", "Worker"]
