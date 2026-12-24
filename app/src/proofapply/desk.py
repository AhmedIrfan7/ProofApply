"""Runs applications in the background and remembers where each one is."""

from __future__ import annotations

import logging
import threading
import uuid
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from proofapply_verifier import GitError
from proofapply_verifier.chat import ChatError

from .apart import Tell
from .application import Application, NotApprovedError
from .flow import MAX_PROJECTS
from .graph import Decisions, State, Tools, build_graph
from .job import MAX_POST, Job
from .profile import Profile
from .research import names
from .screenshot import read_screenshots
from .search import SavedSearches
from .tracker import Entry, Stage, Tracker, connect

_log = logging.getLogger(__name__)
_EXPECTED = (ChatError, GitError, NotApprovedError, ValueError)


class Status(StrEnum):
    WORKING = "working"
    NEEDS = "confirm needs"
    CLAIMS = "review claims"
    READY = "ready"
    FAILED = "failed"


class NotNowError(RuntimeError):
    """The application is not waiting for this step."""


@dataclass(frozen=True)
class View:
    """What the student sees."""

    id: str
    status: Status
    progress: str
    job: Job | None
    application: Application | None


class Desk:
    """``tools`` makes the models for one run, given a function that hears the progress."""

    def __init__(self, database: Path, tools: Callable[[Tell], Tools]) -> None:
        self._connection = connect(database)
        self._saver = SqliteSaver(self._connection)
        self._graph = build_graph(self._saver)
        self._tracker = Tracker(database)
        self._searches = SavedSearches(database)
        self._tools = tools
        # One at a time. A computer with one graphics card cannot run two models at once.
        self._pool = ThreadPoolExecutor(1, thread_name_prefix="application")
        self._lock = threading.Lock()
        self._running: set[str] = set()
        self._progress: dict[str, str] = {}

    def close(self) -> None:
        self._pool.shutdown(wait=True, cancel_futures=True)
        self._tracker.close()
        self._searches.close()
        self._connection.close()

    def read_pictures(self, pictures: Sequence[bytes]) -> str:
        """The text of a job post. Nothing is saved until the student starts."""
        return read_screenshots(pictures, self._tools(lambda _: None).ask)

    def start(self, post: str, profile: Profile, addresses: Sequence[str]) -> str:
        if not post.strip() or len(post) > MAX_POST:
            raise ValueError(f"A job post needs 1 to {MAX_POST:,} characters")
        if not 1 <= len(addresses) <= MAX_PROJECTS:
            raise ValueError(f"Choose 1 to {MAX_PROJECTS} repositories")
        _ = profile.candidate
        name = str(uuid.uuid4())
        first: State = {
            "post": post,
            "addresses": list(addresses),
            "profile": profile.model_dump(mode="json"),
        }
        self._tracker.add(name)
        self._run(name, first)
        return name

    def all(self) -> list[tuple[Entry, View]]:
        """Every application, the newest first."""
        return [(entry, self.view(entry.id)) for entry in self._tracker.newest_first()]

    def last_details(self) -> tuple[Profile, list[str]] | None:
        """What the student entered last time, so that they do not have to type it again."""
        for entry in self._tracker.newest_first():
            values = self._graph.get_state(_config(entry.id)).values
            if values:
                return Profile.model_validate(values["profile"]), values["addresses"]
        return None

    def move(self, name: str, stage: Stage) -> None:
        self._tracker.move(name, stage)

    def delete(self, name: str) -> None:
        """Remove everything about one application from this computer."""
        job = self.view(name).job  # Fails if there is none.
        with self._lock:
            if name in self._running:
                raise NotNowError("Wait until this step is finished, then delete it")
            self._saver.delete_thread(name)
            self._tracker.remove(name)
            self._progress.pop(name, None)
        if job and job.company:
            self._searches.forget(lambda query: names(job.company, query))
        with self._saver.lock:
            # Changes wait in a second file first. Empty that one too.
            self._connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def confirm(self, name: str, needs: Sequence[str]) -> None:
        if not needs:
            raise ValueError("Keep at least one need")
        self._expect(name, Status.NEEDS)
        self._run(name, Command(resume=list(needs)))

    def decide(
        self, name: str, decisions: Mapping[str, bool], *, keep_opening: bool = True
    ) -> None:
        """Approve or reject claims. Claims that are not named stay undecided."""
        view = self._expect(name, Status.CLAIMS)
        waiting = {claim.id for claim in view.application.undecided} if view.application else set()
        if not decisions or not set(decisions) <= waiting:
            raise ValueError("Decide about claims that are still waiting")
        answer: Decisions = {"claims": dict(decisions), "keep_opening": keep_opening}
        self._run(name, Command(resume=answer))

    def retry(self, name: str) -> None:
        """Go on from the last finished step."""
        self._expect(name, Status.FAILED)
        self._run(name, None)

    def view(self, name: str) -> View:
        with self._lock:
            running, progress = name in self._running, self._progress.get(name, "")
        saved = self._graph.get_state(_config(name))
        if not (saved.values or saved.next or running):
            raise KeyError(name)
        job, application = saved.values.get("job"), saved.values.get("application")
        waiting = [item.value for item in saved.interrupts]
        if running:
            status = Status.WORKING
        elif waiting:
            status = Status.NEEDS if waiting == ["needs"] else Status.CLAIMS
        elif saved.next:
            status = Status.FAILED
            progress = progress or "The program was closed before this step was finished"
        else:
            status = Status.READY
        return View(
            name,
            status,
            progress,
            Job.model_validate(job) if job else None,
            Application.model_validate(application) if application else None,
        )

    def _expect(self, name: str, status: Status) -> View:
        view = self.view(name)
        if view.status is not status:
            raise NotNowError(f"This application is not waiting for that. Status: {view.status}")
        return view

    def _run(self, name: str, given: State | Command[Any] | None) -> None:
        with self._lock:
            if name in self._running:
                raise NotNowError("This application is already being worked on")
            self._running.add(name)
            self._progress[name] = "Waiting for its turn"
        self._pool.submit(self._work, name, given)

    def _work(self, name: str, given: State | Command[Any] | None) -> None:
        def tell(text: str) -> None:
            with self._lock:
                self._progress[name] = text

        try:
            tools = self._tools(tell)
            if tools.search:
                tools = replace(tools, search=self._searches.through(tools.search))
            self._graph.invoke(given, _config(name), context=tools)
            tell("")
        except _EXPECTED as error:
            tell(str(error))
        except Exception:
            # The details may hold code or keys, so they stay in the log on this computer.
            _log.exception("Application %s failed", name)
            tell("Something went wrong on our side")
        finally:
            with self._lock:
                self._running.discard(name)


def _config(name: str) -> RunnableConfig:
    return {"configurable": {"thread_id": name}}
