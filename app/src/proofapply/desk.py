"""Runs applications in the background and remembers where each one is."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.graph import START
from langgraph.types import Command
from proofapply_verifier import GitError
from proofapply_verifier.chat import ChatError

from .apart import Tell
from .application import Application, NotApprovedError
from .crew import Crew, NotNowError
from .flow import MAX_PROJECTS, rewrite
from .graph import Decisions, State, Tools, build_graph
from .job import MAX_POST, Job
from .profile import Profile
from .screenshot import read_screenshots
from .shelf import Shelf, Work
from .tracker import Entry, Stage

MAX_WISH = 300
_EXPECTED = (ChatError, GitError, NotApprovedError, ValueError)


class Status(StrEnum):
    WORKING = "working"
    NEEDS = "confirm needs"
    CLAIMS = "review claims"
    READY = "ready"
    FAILED = "failed"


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

    def __init__(
        self,
        shelf: Shelf,
        tools: Callable[[Tell], Tools],
        crew: Crew,
        student: str | None = None,
    ) -> None:
        self._shelf = shelf
        self._graph = build_graph(shelf.saver)
        self._tools = tools
        self._crew = crew
        self._student = student

    def read_pictures(self, pictures: Sequence[bytes]) -> str:
        """The text of a job post. Nothing is saved until the student starts."""
        return read_screenshots(pictures, self._tools(lambda _: None).ask)

    def start(self, post: str, profile: Profile, addresses: Sequence[str]) -> str:
        post = post.replace("\0", "")  # Databases cannot keep this character in a text.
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
        self._run(name, None, first=first)
        return name

    def all(self) -> list[tuple[Entry, View]]:
        """Every application, the newest first."""
        found = []
        for entry in self._shelf.newest_first():
            with suppress(KeyError):  # We were stopped before anything was saved for it.
                found.append((entry, self.view(entry.id)))
        return found

    def last_details(self) -> tuple[Profile, list[str]] | None:
        """What the student entered last time, so that they do not have to type it again."""
        for entry in self._shelf.newest_first():
            values = self._graph.get_state(_config(entry.id)).values
            if values:
                return Profile.model_validate(values["profile"]), values["addresses"]
        return None

    def move(self, name: str, stage: Stage) -> None:
        self._shelf.move(name, stage)

    def delete(self, name: str) -> None:
        """Remove everything about one application."""
        job = self.view(name).job  # Fails if there is none.
        self._crew.hold(name)
        try:
            self._shelf.remove(name, job.company if job else "")
        finally:
            self._crew.let_go(name, forget=True)

    def confirm(self, name: str, needs: Sequence[str]) -> None:
        if not needs:
            raise ValueError("Keep at least one need")
        self._expect(name, Status.NEEDS)
        self._run(name, Command(resume=list(needs)))

    def decide(
        self, name: str, decisions: Mapping[str, bool], *, keep_opening: bool | None = None
    ) -> None:
        """Approve or reject claims, or add some that the draft leaves out.

        What is not named stays undecided.
        """
        application = self._expect(name, Status.CLAIMS).application
        open_claims = [*application.undecided, *application.spare] if application else []
        if not set(decisions) <= {claim.id for claim in open_claims} or (
            not decisions and keep_opening is None
        ):
            raise ValueError("Decide about claims that are still waiting")
        answer: Decisions = {"claims": dict(decisions), "keep_opening": keep_opening}
        self._run(name, Command(resume=answer), asks_model=False)

    def rewrite(self, name: str, wish: str) -> None:
        """Another version from the same checked claims. If it fails, the last one stays."""
        view = self.view(name)
        if view.status not in (Status.CLAIMS, Status.READY) or view.application is None:
            raise NotNowError(f"There is nothing to write again. Status: {view.status}")
        if not view.application.usable:
            raise ValueError("No claims are left to write another version with")
        application, wish = view.application, " ".join(wish.split())
        if len(wish) > MAX_WISH:
            raise ValueError(f"Say what should be different in at most {MAX_WISH} characters")
        self._crew.hold(name, self._student)
        try:
            self._shelf.begin(name, Work.REWRITE)
        except BaseException:
            self._crew.let_go(name)
            raise
        self._crew.run(name, lambda tell: self._write_again(name, application, wish, tell))

    def rewrites_left(self, name: str) -> int | None:
        return self._shelf.rewrites_left(name)

    def retry(self, name: str) -> None:
        """Go on from the last finished step."""
        self._expect(name, Status.FAILED)
        self._run(name, None)

    def view(self, name: str) -> View:
        running, progress = self._crew.progress(name)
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

    def _run(
        self,
        name: str,
        given: Command[Any] | None,
        *,
        first: State | None = None,
        asks_model: bool = True,
    ) -> None:
        # A step without a model costs nothing, so it never waits for other applications.
        self._crew.hold(name, self._student if asks_model else None)
        try:
            if first:
                self._shelf.add(name)
                # Saved before it waits for its turn, so that nothing is lost if we stop now.
                self._graph.update_state(_config(name), first, as_node=START)
            if asks_model:
                self._shelf.begin(name, Work.APPLICATION)
            self._crew.run(
                name, lambda tell: self._work(name, given, tell, asks_model), quick=not asks_model
            )
        except BaseException:
            if first:
                self._shelf.remove(name, "")
            self._crew.let_go(name, forget=first is not None)
            raise

    def _work(self, name: str, given: Command[Any] | None, tell: Tell, asks_model: bool) -> None:
        tools, worked = None, False
        try:
            tools = self._tools(tell)
            if tools.search:
                tools = replace(tools, search=self._shelf.through(tools.search))
            self._graph.invoke(given, _config(name), context=tools)
            tell("")
            worked = True
        except _EXPECTED as error:
            tell(str(error))
        finally:
            if asks_model:
                self._shelf.end(name, Work.APPLICATION, tools, worked=worked)

    def _write_again(self, name: str, application: Application, wish: str, tell: Tell) -> None:
        tools, worked = None, False
        try:
            tell("Writing another version")
            tools = self._tools(tell)
            again = rewrite(application, wish, tools.ask).model_dump(mode="json")
            self._graph.update_state(_config(name), {"application": again}, as_node="write")
            self._graph.invoke(None, _config(name), context=tools)
            tell("")
            worked = True
        except _EXPECTED as error:
            tell(f"We could not write another version. {error}")
        finally:
            self._shelf.end(name, Work.REWRITE, tools, worked=worked)


def _config(name: str) -> RunnableConfig:
    return {"configurable": {"thread_id": name}}
