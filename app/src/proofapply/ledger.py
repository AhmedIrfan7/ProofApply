"""The evidence ledger: everything we checked, and what we found."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from textwrap import dedent

from proofapply_verifier import (
    Candidate,
    ClaimResult,
    Index,
    Repo,
    Role,
    TechnologyResult,
    Verdict,
    build_index,
    check_technologies,
    commit_period,
    git_commits,
)
from proofapply_verifier.technologies import known_technologies
from pydantic import BaseModel, ConfigDict

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_MIN_COMMITS = 5
"""Fewer could be an accident, and would not show that somebody works with Git."""


@dataclass(frozen=True)
class Project:
    """One of the student's repositories, opened at a fixed commit."""

    name: str
    repo: Repo
    index: Index

    @classmethod
    def load(cls, name: str, repo: Repo) -> Project:
        return cls(name, repo, build_index(repo))


class _Record(BaseModel):
    model_config = ConfigDict(frozen=True)


class Place(_Record):
    path: str
    cell: int | None
    line: int
    text: str
    link: str | None


class Passage(_Record):
    """Lines of evidence that follow each other."""

    path: str
    cell: int | None
    first: int
    last: int
    text: str
    link: str | None

    @property
    def where(self) -> str:
        file = f"{self.path}, cell {self.cell}" if self.cell else self.path
        if self.first == self.last:
            return f"{file}, line {self.first}"
        return f"{file}, lines {self.first} to {self.last}"


def passages(places: Iterable[Place]) -> list[Passage]:
    """Easier to read than single lines. The passage that was named first stays first."""
    lines = {(place.path, place.cell, place.line): place for place in places}
    found = []
    while lines:
        path, cell, first = next(iter(lines))
        while (path, cell, first - 1) in lines:
            first -= 1
        last = first
        while (path, cell, last + 1) in lines:
            last += 1
        together = [lines.pop((path, cell, number)) for number in range(first, last + 1)]
        found.append(
            Passage(
                path=path,
                cell=cell,
                first=first,
                last=last,
                text=dedent("\n".join(place.text for place in together)),
                link=_link(together[0].link, together[-1].link),
            )
        )
    return found


def _link(first: str | None, last: str | None) -> str | None:
    """From one line to another. Links to notebooks already show the whole cell."""
    end = re.search(r"#(L\d+)$", last or "")
    if first == last or first is None or end is None:
        return first
    return f"{first}-{end[1]}"


class Claim(_Record):
    """One checked sentence. It goes into the CV word for word or not at all."""

    id: str
    project: str
    text: str
    needs: tuple[str, ...]
    partly: tuple[str, ...] = ()
    """Those of the needs that it shows only a part of."""
    commit: str
    verdict: Verdict
    reason: str
    passed: bool
    """Whether every fixed rule was met. The student still has to approve it."""
    role: Role | None
    evidence: tuple[Place, ...]
    explanation: str | None

    @property
    def part(self) -> str:
        """What the student did, to follow "You" or "The applicant". Empty if nobody knows."""
        return {
            Role.BUILT: "wrote this code",
            Role.CONTRIBUTED: "wrote a part of this code",
        }.get(self.role or Role.UNKNOWN, "")

    @classmethod
    def record(cls, id: str, project: str, needs: Sequence[str], result: ClaimResult) -> Claim:
        reason = f"{result.reason}: {result.detail}" if result.detail else str(result.reason)
        return cls(
            id=id,
            project=project,
            text=result.claim,
            needs=tuple(needs),
            commit=result.commit,
            verdict=result.verdict,
            reason=reason,
            passed=result.passed,
            role=result.authorship.role if result.authorship else None,
            evidence=tuple(
                Place(
                    path=item.path, cell=item.cell, line=item.line, text=item.text, link=item.link
                )
                for item in result.evidence
            ),
            explanation=result.explanation,
        )


def full_name(name: str, projects: Iterable[str]) -> str:
    """The project that a model means. Small models often write only "demo" for "sara/demo"."""
    name = name.strip().casefold()
    exact = [project for project in projects if project.casefold() == name]
    short = [project for project in projects if project.casefold().rpartition("/")[2] == name]
    found = exact or short
    return found[0] if len(found) == 1 else ""


def cv_name(technology: str) -> str:
    """Code uses Redis through a client library, but people write "Redis"."""
    return technology.removesuffix(" client")


class Skill(_Record):
    """A technology that fixed rules found in use, in code the student worked on."""

    technology: str
    project: str
    commit: str
    role: Role | None
    path: str
    link: str | None

    @classmethod
    def record(cls, project: str, result: TechnologyResult) -> Skill:
        best = result.evidence[0]
        return cls(
            technology=cv_name(result.technology),
            project=project,
            commit=result.commit,
            role=result.authorship.role if result.authorship else None,
            path=best.path,
            link=best.link,
        )


class Ledger(_Record):
    claims: tuple[Claim, ...] = ()
    skills: tuple[Skill, ...] = ()
    links: Mapping[str, str] = {}
    """The web address of each project."""
    periods: Mapping[str, str] = {}
    """When the student committed to each project, such as "Mar 2026 - Nov 2026"."""
    left_out: tuple[str, ...] = ()
    """Projects without a commit by the student."""

    @property
    def usable(self) -> list[Claim]:
        """Claims that the student may approve."""
        return [claim for claim in self.claims if claim.passed]


_TEST_TOOLS = {"Jest", "Playwright", "Puppeteer", "Selenium", "Vitest", "pytest"}


def find_period(project: Project, candidate: Candidate) -> str:
    """The months of the student's first and last commit."""
    period = commit_period(project.repo, candidate)
    months = [f"{_MONTHS[day.month - 1]} {day.year}" for day in period or ()]
    return " - ".join(dict.fromkeys(months))


def find_skills(projects: Sequence[Project], candidate: Candidate) -> list[Skill]:
    """Every technology we know that the student verifiably used, without any AI."""

    def look(project: Project) -> list[Skill]:
        # First without the history, because looking up authors is slow.
        names = _verified(check_technologies(project.repo, order))
        found = check_technologies(project.repo, list(names), candidate)
        return [Skill.record(project.name, result) for result in _verified(found).values()]

    def look_at_git(project: Project) -> Skill | None:
        number = git_commits(project.repo, candidate)
        address = project.repo.web_url
        if number < _MIN_COMMITS:
            return None
        by = f"?author={candidate.github_login}" if candidate.github_login else ""
        return Skill(
            technology="Git",
            project=project.name,
            commit=project.repo.commit,
            role=None,
            path=f"{number} commits",
            link=f"{address}/commits{by}" if address else None,
        )

    order = known_technologies()
    with ThreadPoolExecutor(4) as pool:
        skills = [skill for found in pool.map(look, projects) for skill in found]
        skills += filter(None, pool.map(look_at_git, projects))
    names = [*(cv_name(name) for name in order), "Git"]
    return sorted(skills, key=lambda skill: names.index(skill.technology))


def _verified(results: Sequence[TechnologyResult]) -> dict[str, TechnologyResult]:
    """What only the tests use is no skill, unless it is a tool for tests."""
    return {
        item.technology: item
        for item in results
        if item.verdict is Verdict.VERIFIED
        if not item.only_in_tests or item.technology in _TEST_TOOLS
    }
