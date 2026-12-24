"""The steps from a job post to a draft."""

from __future__ import annotations

import tempfile
from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from functools import partial
from pathlib import Path

from proofapply_verifier import Ask, Repo, has_commits

from .apart import Tell, run_apart
from .application import Application
from .ask import AskModel
from .investigate import Budget, investigate
from .job import Job, read_job
from .ledger import Ledger, Project, find_skills
from .profile import Profile
from .write import write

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


def gather_apart(
    job: Job,
    profile: Profile,
    addresses: Sequence[str],
    ask: AskModel,
    judge: Ask,
    budget: Budget | None,
    tell: Tell,
) -> Application:
    """Copy the projects and work on them in a separate process with hard limits."""
    work = partial(_gather, job, profile, addresses, ask, judge, budget)
    return Application.model_validate_json(run_apart(work, tell))


def _gather(
    job: Job,
    profile: Profile,
    addresses: Sequence[str],
    ask: AskModel,
    judge: Ask,
    budget: Budget | None,
    tell: Tell,
) -> str:
    tell("Copying the projects")
    with open_projects(addresses) as projects:
        return collect(job, profile, projects, ask, judge, budget, tell).model_dump_json()


def prepare(
    post: str,
    profile: Profile,
    projects: Sequence[Project],
    ask: AskModel,
    judge: Ask,
    budget: Budget | None = None,
    tell: Tell = lambda _: None,
) -> Application:
    """Everything up to the point where the student has to decide."""
    tell("Reading the job post")
    return collect(read_job(post, ask), profile, projects, ask, judge, budget, tell)


def collect(
    job: Job,
    profile: Profile,
    projects: Sequence[Project],
    ask: AskModel,
    judge: Ask,
    budget: Budget | None = None,
    tell: Tell = lambda _: None,
) -> Application:
    """Search the code, check every claim and choose the best ones."""
    own = [project for project in projects if has_commits(project.repo, profile.candidate)]
    if not own:
        raise NoCommitsError(
            "We found no commits by you in these projects. Start again and add the email"
            " addresses you commit with. The command 'git config user.email' shows yours."
        )
    left_out = tuple(project.name for project in projects if project not in own)
    projects = own
    tell(f"Found {len(job.needs)} needs. Looking for technologies in {len(projects)} projects")
    skills = find_skills(projects, profile.candidate)
    tell(f"Found {len(skills)} uses of known technologies. Looking for claims")
    claims = investigate(job, projects, profile.candidate, ask, judge, budget, tell)
    ledger = Ledger(claims, skills)
    tell(f"{len(ledger.usable)} of {len(claims)} claims passed. Choosing the best ones")
    draft = write(job, ledger, ask)
    return Application(
        job=job,
        profile=profile,
        claims=tuple(claims),
        skills=tuple(skills),
        draft=draft,
        left_out=left_out,
        links={project.name: project.repo.web_url for project in projects if project.repo.web_url},
    )
