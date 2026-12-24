"""Does slow work in the background and knows how far each application is."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from .apart import Tell

_log = logging.getLogger(__name__)


class NotNowError(RuntimeError):
    """The application is not waiting for this step."""


class Crew:
    """One worker is right for one computer, because its graphics card runs one model."""

    def __init__(self, workers: int = 1, most_waiting: int = 100) -> None:
        self._pool = ThreadPoolExecutor(workers, thread_name_prefix="application")
        self._lock = threading.Lock()
        self._most = workers + most_waiting
        self._running: dict[str, str | None] = {}
        self._progress: dict[str, str] = {}

    def close(self) -> None:
        self._pool.shutdown(wait=True, cancel_futures=True)

    def progress(self, name: str) -> tuple[bool, str]:
        """Whether someone works on it now, and the last thing we heard."""
        with self._lock:
            return name in self._running, self._progress.get(name, "")

    def hold(self, name: str, student: str | None = None) -> None:
        """Take the application, so that nobody can start or delete it at the same time.

        A named student can only have one application in work at a time.
        """
        with self._lock:
            if name in self._running:
                raise NotNowError("Wait until this step is finished")
            if student is not None and student in self._running.values():
                raise NotNowError("Wait until your other application is finished")
            if len(self._running) >= self._most:
                raise NotNowError("Many students are using this right now. Try again in a minute")
            self._running[name] = student
            self._progress[name] = "Waiting for its turn"

    def let_go(self, name: str, *, forget: bool = False) -> None:
        with self._lock:
            self._running.pop(name, None)
            if forget:
                self._progress.pop(name, None)

    def run(self, name: str, work: Callable[[Tell], None]) -> None:
        """Do the work on an application that we hold, then let it go."""

        def tell(text: str) -> None:
            with self._lock:
                self._progress[name] = text

        def job() -> None:
            try:
                work(tell)
            except Exception:
                _log.exception("Application %s failed", name)
                tell("Something went wrong on our side")
            finally:
                self.let_go(name)

        self._pool.submit(job)
