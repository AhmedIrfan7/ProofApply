"""The same steps with two pauses for the student, saved so that they can come back later.

LangGraph only runs the steps and saves what they return. The verifier never imports it
(decision D5). Models and keys are passed in for each run and are never part of what is
saved.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, TypedDict

import langsmith
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime
from langgraph.types import interrupt
from proofapply_verifier import Ask

from .apart import Tell
from .application import Application
from .ask import AskModel
from .flow import collect_apart, compose
from .investigate import Budget
from .job import Job, read_job
from .ledger import Ledger
from .profile import Profile
from .research import Company, research
from .search import Search


class Decisions(TypedDict):
    claims: dict[str, bool]
    keep_opening: bool | None
    """None if the student has not decided yet."""


class State(TypedDict, total=False):
    """Plain data only, so that a saved application can always be read again."""

    post: str
    addresses: list[str]
    profile: dict[str, Any]
    job: dict[str, Any]
    company: dict[str, Any]
    ledger: dict[str, Any]
    application: dict[str, Any]


Collect = Callable[[Job, Profile, Sequence[str], AskModel, Ask, Budget | None, Tell], Ledger]


@dataclass(frozen=True)
class Tools:
    """What one run may use. Never saved."""

    ask: AskModel
    judge: Ask
    tell: Tell = lambda _: None
    budget: Budget | None = None
    search: Search | None = None
    collect: Collect = collect_apart


Graph = CompiledStateGraph[State, Tools, State, State]


def build_graph(saver: BaseCheckpointSaver[Any]) -> Graph:
    # LangGraph brings a library that can send every step to an outside service, code and
    # personal details included. A setting left over from another project must not turn it on.
    langsmith.configure(enabled=False)
    graph = StateGraph(State, context_schema=Tools)
    graph.add_node("read", _read)
    graph.add_node("confirm", _confirm)
    graph.add_node("research", _research)
    graph.add_node("collect", _collect)
    graph.add_node("write", _write)
    graph.add_node("review", _review)
    graph.add_edge(START, "read")
    graph.add_edge("read", "confirm")
    # Neither of these two can see what the other one reads.
    graph.add_edge("confirm", "research")
    graph.add_edge("confirm", "collect")
    graph.add_edge(["research", "collect"], "write")
    graph.add_conditional_edges("write", _next, ["review", END])
    graph.add_conditional_edges("review", _next, ["review", END])
    return graph.compile(checkpointer=saver)


def _read(state: State, runtime: Runtime[Tools]) -> State:
    runtime.context.tell("Reading the job post")
    job = read_job(state["post"], runtime.context.ask)
    return {"job": job.model_dump(mode="json")}


def _confirm(state: State) -> State:
    """Wait for the student to say which needs we understood correctly."""
    kept = set(interrupt("needs"))
    job = Job.model_validate(state["job"])
    needs = tuple(need for need in job.needs if need.id in kept)
    return {"job": job.model_copy(update={"needs": needs}).model_dump(mode="json")}


def _research(state: State, runtime: Runtime[Tools]) -> State:
    tools = runtime.context
    job = Job.model_validate(state["job"])
    company = research(job, state["post"], tools.ask, tools.search)
    return {"company": company.model_dump(mode="json")}


def _collect(state: State, runtime: Runtime[Tools]) -> State:
    tools = runtime.context
    ledger = tools.collect(
        Job.model_validate(state["job"]),
        Profile.model_validate(state["profile"]),
        state["addresses"],
        tools.ask,
        tools.judge,
        tools.budget,
        tools.tell,
    )
    return {"ledger": ledger.model_dump(mode="json")}


def _write(state: State, runtime: Runtime[Tools]) -> State:
    runtime.context.tell("Choosing the best claims")
    application = compose(
        Job.model_validate(state["job"]),
        Profile.model_validate(state["profile"]),
        Ledger.model_validate(state["ledger"]),
        Company.model_validate(state["company"]),
        runtime.context.ask,
    )
    return {"application": application.model_dump(mode="json")}


def _review(state: State) -> State:
    """Wait for decisions about claims. Each answer is saved before we wait again."""
    application = Application.model_validate(state["application"])
    answer: Decisions = interrupt("claims")
    keep = answer["keep_opening"]
    if application.waiting_opening and keep is not None:
        application = application.approve_opening() if keep else application.without_opening()
    decisions = answer["claims"]
    for claim in application.undecided:
        if claim.id in decisions:
            yes = decisions[claim.id] is True
            application = (application.approve if yes else application.reject)(claim.id)
    for claim in application.spare:
        if claim.id in decisions:
            yes = decisions[claim.id] is True
            application = (application.add if yes else application.reject)(claim.id)
    return {"application": application.model_dump(mode="json")}


def _next(state: State) -> str:
    """Only finished when nothing in the draft waits for a yes or a no."""
    application = Application.model_validate(state["application"])
    return "review" if application.undecided or application.waiting_opening else END
