"""The steps from a job post to a draft."""

from __future__ import annotations

import tempfile
from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from functools import partial
from pathlib import Path

from proofapply_verifier import Ask, Repo, has_commits
from proofapply_verifier.chat import Chat
from pydantic import BaseModel

from .apart import Bounds, Tell, run_apart
from .application import Application
from .ask import AskModel, ChatModel
from .investigate import Budget, investigate
from .job import Job, read_job
from .ledger import Ledger, Project, find_period, find_skills
from .needs import match_needs
from .profile import Profile
from .research import Company, research
from .search import Search
from .write import Before, write

MAX_PROJECTS = 8


class NoCommitsError(ValueError):
    """Nothing in these projects is by the student, or we do not know their addresses."""


@contextmanager
def open_projects(addresses: Sequence[str]) -> Iterator[list[Project]]:
    """Copies of public GitHub repositories, deleted as soon as the work ends."""
    addresses = list(dict.fromkeys(address.strip().rstrip("/") for address in addresses))
    if not 1 <= len(addresses) <= MAX_PROJECTS:
        raise ValueError(f"Choose 1 to {MAX_PROJECTS} repositories")

    with tempfile.TemporaryDirectory(prefix="proofapply-") as folder:

        def load(numbered: tuple[int, str]) -> Project:
            number, address = numbered
            repo = Repo.clone(address, Path(folder) / f"{number}.git")
            name = "/".join(address.removesuffix(".git").split("/")[-2:])
            return Project.load(name, repo)

        with ThreadPoolExecutor(4) as pool:
            projects = list(pool.map(load, enumerate(addresses)))
        yield projects


def collect_apart(
    job: Job,
    profile: Profile,
    addresses: Sequence[str],
    ask: AskModel,
    judge: Ask,
    budget: Budget | None,
    tell: Tell,
    *,
    bounds: Bounds | None = None,
) -> Ledger:
    """Copy the projects and work on them in a separate process with hard limits."""
    heard: list[_Used] = []

    def hear(text: str) -> None:
        if text.startswith(_USED):
            heard.append(_Used.model_validate_json(text.removeprefix(_USED)))
        else:
            tell(text)

    work = partial(_collect, job, profile, addresses, ask, judge, budget)
    try:
        return Ledger.model_validate_json(run_apart(work, hear, bounds))
    finally:
        # The other process had copies of the two models, so ours have counted nothing yet.
        used = heard[-1] if heard else _MOST_USED
        for model, tokens in ((ask, used.ask), (judge, used.judge)):
            if isinstance(model, ChatModel | Chat):
                model.tokens_in += tokens[0]
                model.tokens_out += tokens[1]


class _Used(BaseModel):
    """Tokens in and out."""

    ask: tuple[int, int]
    judge: tuple[int, int]

    @classmethod
    def by(cls, ask: object, judge: object) -> _Used:
        def count(model: object) -> tuple[int, int]:
            return getattr(model, "tokens_in", 0), getattr(model, "tokens_out", 0)

        return cls(ask=count(ask), judge=count(judge))


_USED = "\0used "
_MOST_USED = _Used(ask=(150_000, 50_000), judge=(150_000, 50_000))
"""When the process was stopped before it could tell us. Better too much than too little."""


def _collect(
    job: Job,
    profile: Profile,
    addresses: Sequence[str],
    ask: AskModel,
    judge: Ask,
    budget: Budget | None,
    tell: Tell,
) -> str:
    before = _Used.by(ask, judge)
    try:
        tell("Copying the projects")
        with open_projects(addresses) as projects:
            return collect(job, profile, projects, ask, judge, budget, tell).model_dump_json()
    finally:
        after = _Used.by(ask, judge)
        new = _Used(
            ask=(after.ask[0] - before.ask[0], after.ask[1] - before.ask[1]),
            judge=(after.judge[0] - before.judge[0], after.judge[1] - before.judge[1]),
        )
        tell(_USED + new.model_dump_json())


def prepare(
    post: str,
    profile: Profile,
    projects: Sequence[Project],
    ask: AskModel,
    judge: Ask,
    budget: Budget | None = None,
    tell: Tell = lambda _: None,
    search: Search | None = None,
) -> Application:
    """Everything up to the point where the student has to decide."""
    tell("Reading the job post")
    job = read_job(post, ask)
    ledger = collect(job, profile, projects, ask, judge, budget, tell)
    company = research(job, post, ask, search, tell)
    tell("Choosing the best claims")
    return compose(job, profile, ledger, company, ask)


def collect(
    job: Job,
    profile: Profile,
    projects: Sequence[Project],
    ask: AskModel,
    judge: Ask,
    budget: Budget | None = None,
    tell: Tell = lambda _: None,
) -> Ledger:
    """Search the code and check every claim."""
    own = [project for project in projects if has_commits(project.repo, profile.candidate)]
    if not own:
        raise NoCommitsError(
            "We found no commits by you in these projects. Start again and add the email"
            " addresses you commit with. The command 'git config user.email' shows yours."
        )
    tell("Looking for the technologies that your projects use")
    skills = find_skills(own, profile.candidate)
    tell(f"Found {len(skills)} uses of known technologies. Looking for claims")
    claims = investigate(job, own, profile.candidate, ask, judge, budget, tell, skills)
    tell(f"{sum(claim.passed for claim in claims)} of {len(claims)} claims passed")
    return Ledger(
        claims=tuple(claims),
        skills=tuple(skills),
        links={project.name: project.repo.web_url for project in own if project.repo.web_url},
        periods={project.name: find_period(project, profile.candidate) for project in own},
        left_out=tuple(project.name for project in projects if project not in own),
    )


def compose(
    job: Job, profile: Profile, ledger: Ledger, company: Company, ask: AskModel
) -> Application:
    """Choose the best claims. This step never sees code or the web."""
    claims = match_needs(job, ledger.claims, ask)
    usable = [claim for claim in claims if claim.passed]
    return Application(
        job=job,
        profile=profile,
        company=company,
        claims=claims,
        skills=ledger.skills,
        links=ledger.links,
        periods=ledger.periods,
        left_out=ledger.left_out,
        draft=write(job, usable, ledger.skills, company, ask),
        approved_opening="",
    )


def rewrite(application: Application, wish: str, ask: AskModel) -> Application:
    """Another version from the same checked claims, without those that were turned down."""
    draft = write(
        application.job,
        application.usable,
        application.skills,
        application.company,
        ask,
        Before(application.draft, application.old_openings, wish),
    )
    return application.rewritten(draft)
