"""Loads the test claims and refuses a file that breaks the rules."""

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

TYPES = ("technology", "feature", "number", "role")

_ID = re.compile(r"CB-\d{3}")
_COMMIT = re.compile(r"[0-9a-f]{40}")
_REPOSITORY = re.compile(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+")
_PERSON = re.compile(r"[A-Za-z0-9-]+")

_FILE_KEYS = {"split", "note", "projects", "claims"}
_PROJECT_KEYS = {"id", "repository", "commit", "licence"}
# There is no key for the answer: it must never sit next to the claim.
_CLAIM_KEYS = {"id", "project", "type", "claim", "look_at"}
_OPTIONAL_CLAIM_KEYS = {"search", "person"}


class ClaimsError(Exception):
    """The claims file breaks one or more rules."""


@dataclass(frozen=True)
class Project:
    id: str
    repository: str
    commit: str
    licence: str

    @property
    def url(self) -> str:
        return f"https://github.com/{self.repository}/tree/{self.commit}"


@dataclass(frozen=True)
class Place:
    """Lines of a file where a reader could start looking."""

    path: str
    first: int
    last: int


@dataclass(frozen=True)
class Claim:
    id: str
    project: Project
    type: str
    text: str
    look_at: tuple[Place, ...]
    search: str | None
    person: str | None

    def links(self) -> list[tuple[str, str]]:
        """(label, address) pairs, fixed to the project's commit."""
        base = f"https://github.com/{self.project.repository}"
        commit = self.project.commit
        found = []
        for place in self.look_at:
            # GitHub only shows line numbers in a Markdown file with plain=1.
            plain = "?plain=1" if place.path.endswith(".md") else ""
            address = f"{base}/blob/{commit}/{quote(place.path)}{plain}"
            label = f"{place.path}, lines {place.first}-{place.last}"
            found.append((label, f"{address}#L{place.first}-L{place.last}"))
        if self.person:
            query = urlencode({"author": self.person})
            found.append((f"Commits by {self.person}", f"{base}/commits/{commit}/?{query}"))
        return found

    def search_link(self) -> str | None:
        if not self.search:
            return None
        words = f"repo:{self.project.repository} {self.search}"
        return "https://github.com/search?" + urlencode({"type": "code", "q": words})


@dataclass(frozen=True)
class Claims:
    split: str
    projects: tuple[Project, ...]
    claims: tuple[Claim, ...]


def load(path: Path) -> Claims:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ClaimsError(f"{path.name}: cannot be read: {error}") from error
    problems = list(_problems(raw))
    if problems:
        raise ClaimsError("\n".join(f"{path.name}: {problem}" for problem in problems))
    projects = {p["id"]: Project(**p) for p in raw["projects"]}
    return Claims(
        split=raw["split"],
        projects=tuple(projects.values()),
        claims=tuple(
            Claim(
                id=c["id"],
                project=projects[c["project"]],
                type=c["type"],
                text=c["claim"],
                look_at=tuple(Place(p["path"], *p["lines"]) for p in c["look_at"]),
                search=c.get("search"),
                person=c.get("person"),
            )
            for c in raw["claims"]
        ),
    )


def _problems(raw: Any) -> Iterator[str]:
    if not isinstance(raw, dict) or set(raw) != _FILE_KEYS:
        yield f"must have exactly these keys: {', '.join(sorted(_FILE_KEYS))}"
        return
    if not _is_text(raw["split"]) or not _is_text(raw["note"]):
        yield "split and note must be text"
    if not isinstance(raw["projects"], list) or not isinstance(raw["claims"], list):
        yield "projects and claims must be lists"
        return

    projects: set[str] = set()
    for project in raw["projects"]:
        yield from _project_problems(project, projects)

    ids: set[str] = set()
    texts: set[tuple[str, str]] = set()
    for claim in raw["claims"]:
        yield from _claim_problems(claim, projects, ids, texts)


def _project_problems(project: Any, seen: set[str]) -> Iterator[str]:
    if not isinstance(project, dict) or set(project) != _PROJECT_KEYS:
        yield f"a project must have exactly these keys: {', '.join(sorted(_PROJECT_KEYS))}"
        return
    if not all(_is_text(value) for value in project.values()):
        yield f"project {project['id']!r}: every value must be text"
        return
    name = project["id"]
    if name in seen:
        yield f"project {name}: listed twice"
    seen.add(name)
    if not _REPOSITORY.fullmatch(project["repository"]):
        yield f"project {name}: repository must look like owner/name"
    if not _COMMIT.fullmatch(project["commit"]):
        yield f"project {name}: commit must be the full 40-character id"


def _claim_problems(
    claim: Any, projects: set[str], ids: set[str], texts: set[tuple[str, str]]
) -> Iterator[str]:
    if not isinstance(claim, dict) or _CLAIM_KEYS - set(claim):
        yield f"a claim must have these keys: {', '.join(sorted(_CLAIM_KEYS))}"
        return
    name = claim["id"]
    if extra := set(claim) - _CLAIM_KEYS - _OPTIONAL_CLAIM_KEYS:
        yield f"claim {name}: unknown keys: {', '.join(sorted(extra))}"
    words = [claim[key] for key in ("id", "project", "type", "claim")]
    words += [claim[key] for key in _OPTIONAL_CLAIM_KEYS if key in claim]
    if not all(_is_text(word) for word in words):
        yield f"claim {name}: every value except look_at must be text"
        return

    if not _ID.fullmatch(name):
        yield f"claim {name}: id must look like CB-001"
    if name in ids:
        yield f"claim {name}: id used twice"
    ids.add(name)
    if claim["project"] not in projects:
        yield f"claim {name}: unknown project {claim['project']}"
    if claim["type"] not in TYPES:
        yield f"claim {name}: type must be one of {', '.join(TYPES)}"
    key = (claim["project"], claim["claim"])
    if key in texts:
        yield f"claim {name}: same text as another claim about this project"
    texts.add(key)

    if claim["type"] == "role":
        if not _PERSON.fullmatch(claim.get("person", "")):
            yield f"claim {name}: a role claim must name a GitHub user"
    elif not claim["look_at"]:
        yield f"claim {name}: needs at least one place to look"
    yield from _place_problems(name, claim["look_at"])


def _place_problems(name: str, places: Any) -> Iterator[str]:
    if not isinstance(places, list):
        yield f"claim {name}: look_at must be a list"
        return
    for place in places:
        if not isinstance(place, dict) or set(place) != {"path", "lines"}:
            yield f"claim {name}: a place needs exactly a path and lines"
            continue
        path, lines = place["path"], place["lines"]
        if not _is_text(path) or path.startswith("/") or ".." in path.split("/"):
            yield f"claim {name}: path must be inside the repository"
        if (
            not isinstance(lines, list)
            or len(lines) != 2
            or not all(type(line) is int for line in lines)
            or not 1 <= lines[0] <= lines[1]
        ):
            yield f"claim {name}: lines must be a first and a last line"


def _is_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())
