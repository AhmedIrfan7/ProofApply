"""Runs work on a stranger's project in a process of its own, with hard limits.

Reading code never runs it, but a file can still be made to use up memory or time. If that
happens, only this process ends, and the app goes on.
"""

from __future__ import annotations

import json
import logging
import multiprocessing
import os
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from multiprocessing.connection import Connection

from proofapply_verifier import GitError
from proofapply_verifier.chat import ChatError

Tell = Callable[[str], None]
"""Hears what is happening, to show progress."""
Work = Callable[[Tell], str]
"""Has to be a plain function or a partial of one, so that another process can load it."""

_log = logging.getLogger(__name__)


class ApartError(ValueError):
    """The work ended for a reason that the student should hear."""


@dataclass(frozen=True)
class Bounds:
    memory_bytes: int = 3 * 1024**3
    cpu_seconds: int = 600
    """Waiting for an AI model or for Git does not count."""
    total_seconds: int = 3600


def run_apart(work: Work, tell: Tell, bounds: Bounds | None = None) -> str:
    """The text that ``work`` returns. Only text comes back, so nothing in it can run here."""
    bounds = bounds or Bounds()
    context = multiprocessing.get_context("spawn")
    here, there = context.Pipe(duplex=False)
    deadline = time.monotonic() + bounds.total_seconds
    # We own the folder, so the copies are deleted even if the process is stopped halfway.
    with tempfile.TemporaryDirectory(prefix="proofapply-") as folder, here:
        process = context.Process(target=_run, args=(work, there, folder, bounds), daemon=True)
        process.start()
        there.close()
        try:
            while True:
                if not here.poll(max(deadline - time.monotonic(), 0)):
                    raise ApartError("This took too long, so we stopped it")
                try:
                    kind, text = json.loads(here.recv_bytes())
                except EOFError:
                    raise ApartError(
                        "One of these projects needs too much memory or time to read"
                    ) from None
                if kind == "done":
                    return str(text)
                if kind == "sorry":
                    raise ApartError(text)
                if kind == "failed":
                    raise RuntimeError("The work failed. Its own message is above")
                tell(str(text))
        finally:
            process.kill()
            process.join()


def _run(work: Work, parent: Connection, folder: str, bounds: Bounds) -> None:
    def send(kind: str, text: str) -> None:
        parent.send_bytes(json.dumps([kind, text]).encode())

    tempfile.tempdir = folder
    _limit(bounds)
    try:
        result = work(lambda text: send("tell", text))
    except (ChatError, GitError, ValueError) as error:
        send("sorry", str(error))
    except MemoryError:
        send("sorry", "One of these projects needs too much memory to read")
    except Exception:
        _log.exception("Work in a separate process failed")
        send("failed", "")
    else:
        send("done", result)


def _limit(bounds: Bounds) -> None:
    """macOS ignores the limit for memory. Windows has none, so there we only count the time."""
    if sys.platform == "win32":
        threading.Thread(target=_watch_time, args=(bounds.cpu_seconds,), daemon=True).start()
        return
    import resource

    for kind, most in (
        (resource.RLIMIT_AS, bounds.memory_bytes),
        (resource.RLIMIT_CPU, bounds.cpu_seconds),
        (resource.RLIMIT_CORE, 0),
    ):
        _, hard = resource.getrlimit(kind)
        if hard != resource.RLIM_INFINITY:
            most = min(most, hard)
        try:
            resource.setrlimit(kind, (most, most))
        except (OSError, ValueError):
            _log.warning("Could not set a limit for this process")


def _watch_time(cpu_seconds: float) -> None:
    while time.process_time() < cpu_seconds:
        time.sleep(0.5)
    os._exit(1)
