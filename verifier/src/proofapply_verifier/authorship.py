"""Works out how much of the evidence a person wrote.

Git lets anyone type any author name or email, so this shows what the history says.
It is not proof of identity. The web app has to supply emails that GitHub verified.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum
from weakref import WeakKeyDictionary

from .gitrepo import File, Repo, TooLargeError
from .notebook import UnreadableNotebookError, code_lines

# Starting point only. To be tuned on ClaimBench.
BUILT_SHARE = 0.5
_GIT_PROCESSES = 4

# Given three times, -C looks for the original in every file of the repository. The number
# is how many letters and digits have to match. Git's own 40 is so low that short lines two
# people wrote independently count as copies.
_FIND_COPIES = ("-C", "-C", "-C80")
_BLAME_HEADER = re.compile(rb"([0-9a-f]{40}|[0-9a-f]{64}) \d+ (\d+)(?: \d+)?")


class Role(StrEnum):
    BUILT = "built"
    CONTRIBUTED = "contributed to"
    NOT_AUTHOR = "not the author"
    NOT_FOUND = "not in the history"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Candidate:
    """The person making the claim. Names are ignored because they are not unique."""

    emails: frozenset[str] = frozenset()
    github_login: str | None = None

    def __post_init__(self) -> None:
        emails = frozenset(email.strip().casefold() for email in self.emails if email.strip())
        object.__setattr__(self, "emails", emails)
        if not emails and not self.github_login:
            raise ValueError("A candidate needs an email address or a GitHub login")

    def wrote(self, email: str) -> bool:
        email = email.casefold()
        if email in self.emails:
            return True
        if self.github_login is None:
            return False
        login = re.escape(self.github_login.casefold())
        return re.fullmatch(rf"(\d+\+)?{login}@users\.noreply\.github\.com", email) is not None


@dataclass(frozen=True)
class Authorship:
    role: Role
    commits: int = 0
    total_commits: int = 0
    lines: int = 0
    total_lines: int = 0


Spot = tuple[int | None, int]
"""A cell number, for notebooks only, and a line number."""


@dataclass(frozen=True)
class _Version:
    commit: str
    email: str
    blob: str


# A project uses many technologies in the same file, and asking Git about it is slow.
_histories: WeakKeyDictionary[Repo, dict[str, tuple[list[_Version], dict[Spot, str]]]] = (
    WeakKeyDictionary()
)


def check_authorship(
    repo: Repo, evidence: Mapping[str, Mapping[Spot, str]], candidate: Candidate
) -> tuple[Authorship, set[tuple[str, Spot]]]:
    """Compare a candidate with the history of the evidence.

    ``evidence`` maps each file to the lines that prove the claim, with their text. Also
    returns the evidence lines that the candidate wrote.
    """
    if repo.is_shallow:
        return Authorship(Role.UNKNOWN), set()

    known = _histories.setdefault(repo, {})

    def look_up(path: str) -> tuple[list[_Version], dict[Spot, str]]:
        spots = evidence[path]
        if path.lower().endswith(".ipynb"):
            versions = _versions(repo, path)
            return versions, _first_written(repo, path, versions, spots)
        if path not in known:
            known[path] = _versions(repo, path), _blame(repo, path)
        versions, lines = known[path]
        return versions, {spot: lines[spot] for spot in spots if spot in lines}

    commits: dict[str, str] = {}
    line_commits: dict[tuple[str, Spot], str] = {}
    total_lines = sum(len(spots) for spots in evidence.values())
    try:
        with ThreadPoolExecutor(max_workers=_GIT_PROCESSES) as pool:
            for path, (versions, origins) in zip(
                evidence, pool.map(look_up, evidence), strict=True
            ):
                commits.update({version.commit: version.email for version in versions})
                line_commits.update({(path, spot): commit for spot, commit in origins.items()})
    except TooLargeError:
        return Authorship(Role.UNKNOWN), set()

    unknown = sorted(set(line_commits.values()) - commits.keys())
    emails = commits | _commit_emails(repo, unknown)

    own_commits = sum(candidate.wrote(email) for email in commits.values())
    own_lines = {place for place, commit in line_commits.items() if candidate.wrote(emails[commit])}
    # Someone who only changed other lines of these files did not write the evidence.
    if not own_lines and (line_commits or not own_commits):
        # Someone missing from the whole history probably commits with an address we were
        # not given. That is no reason to say that another person did the work.
        role = Role.NOT_AUTHOR if has_commits(repo, candidate) else Role.NOT_FOUND
    elif _share(own_commits, len(commits)) and _share(len(own_lines), total_lines):
        role = Role.BUILT
    else:
        role = Role.CONTRIBUTED
    result = Authorship(role, own_commits, len(commits), len(own_lines), total_lines)
    return result, own_lines


def has_commits(repo: Repo, candidate: Candidate) -> bool:
    """Whether any commit in the whole history is by this person."""
    emails = _parse_emails(repo.git("log", "--no-mailmap", _FORMAT, repo.commit))
    return any(candidate.wrote(email) for email in set(emails.values()))


def git_commits(repo: Repo, candidate: Candidate) -> int:
    """How many commits this person made with Git itself.

    Files that were uploaded on the website of GitHub do not show that somebody can use Git.
    There, GitHub is the committer.
    """
    output = repo.git("log", "--no-mailmap", "--format=%ae%x00%ce", repo.commit)
    pairs = (line.partition("\0") for line in output.decode("utf-8", "replace").splitlines())
    return sum(candidate.wrote(author) and by != "noreply@github.com" for author, _, by in pairs)


def commit_period(repo: Repo, candidate: Candidate) -> tuple[date, date] | None:
    """The days of this person's first and last commit."""
    output = repo.git("log", "--no-mailmap", "--format=%ae%x00%ad", "--date=short", repo.commit)
    days = []
    for line in output.decode("utf-8", "replace").splitlines():
        email, _, day = line.partition("\0")
        if candidate.wrote(email):
            with suppress(ValueError):
                days.append(date.fromisoformat(day))
    # A clock that was wrong gives days before Git existed, or in the future.
    days = [day for day in days if date(2005, 4, 7) <= day <= date.today() + timedelta(days=1)]
    return (min(days), max(days)) if days else None


def _share(own: int, total: int) -> bool:
    return total > 0 and own / total >= BUILT_SHARE


# %ae is the address stored in the commit. %aE would apply the repository's .mailmap
# file, which would let anyone reassign a teammate's work to themselves.
_FORMAT = "--format=%H%x00%ae"


def _parse_emails(output: bytes) -> dict[str, str]:
    found: dict[str, str] = {}
    for line in output.decode("utf-8", "replace").splitlines():
        commit, separator, email = line.partition("\0")
        if separator:
            found[commit] = email
    return found


def _versions(repo: Repo, path: str) -> list[_Version]:
    """Every commit that changed a file, newest first, following renames."""
    output = repo.git(
        "log",
        "--no-mailmap",
        "--no-merges",
        "--topo-order",
        "--follow",
        "--raw",
        "--no-abbrev",
        _FORMAT,
        repo.commit,
        "--",
        path,
    )
    found: list[_Version] = []
    commit = email = ""
    for line in output.decode("utf-8", "replace").splitlines():
        before, separator, after = line.partition("\0")
        if separator:
            commit, email = before, after
        elif line.startswith(":"):
            found.append(_Version(commit, email, blob=line.split()[3]))
    return found


def _commit_emails(repo: Repo, commits: list[str]) -> dict[str, str]:
    if not commits:
        return {}
    wanted = "".join(f"{commit}\n" for commit in commits).encode("ascii")
    return _parse_emails(
        repo.git("log", "--no-mailmap", "--no-walk=unsorted", _FORMAT, "--stdin", stdin=wanted)
    )


def _first_written(
    repo: Repo, path: str, versions: list[_Version], spots: Mapping[Spot, str]
) -> dict[Spot, str]:
    """The commit that first added each line of notebook code.

    Blame does not work here. Running a notebook rewrites its saved outputs, and adding a
    line to a cell also changes the stored form of the line above it. So we compare the
    code in every version instead. When the same line appears several times, the second
    one belongs to the commit where there were first two of them, and so on.
    """
    versions = [version for version in reversed(versions) if version.blob.strip("0")]
    blobs = list(dict.fromkeys(version.blob for version in versions))
    sizes = repo.sizes(blobs)
    if any(size > repo.limits.max_notebook_bytes for size in sizes):
        raise TooLargeError("An old version of a notebook is too large to read")
    wanted = set(spots.values())
    counts: dict[str, Counter[str]] = {}
    files = [File(path, blob, size) for blob, size in zip(blobs, sizes, strict=True)]
    for file, content in repo.read(files):
        try:
            counts[file.blob] = Counter(line for line in code_lines(content) if line in wanted)
        except UnreadableNotebookError:
            counts[file.blob] = Counter()  # A version saved with an unresolved conflict.

    origins: defaultdict[str, list[str]] = defaultdict(list)
    for version in versions:
        for text, count in counts[version.blob].items():
            origins[text] += [version.commit] * (count - len(origins[text]))
    found: dict[Spot, str] = {}
    for spot, text in spots.items():
        if origins[text]:
            found[spot] = origins[text].pop(0)
    return found


def _blame(repo: Repo, path: str) -> dict[Spot, str]:
    """The commit that wrote each line, even if the code was copied or moved here later.

    Always asks about the whole file. Git finds copies by comparing blocks of code, and
    asking about single lines would make every block too short to recognise.
    """
    output = repo.git("blame", "--porcelain", "-w", *_FIND_COPIES, repo.commit, "--", path)
    found: dict[Spot, str] = {}
    for row in output.split(b"\n"):
        # Code lines start with a tab, so file contents can never look like a header.
        match = _BLAME_HEADER.fullmatch(row)
        if match:
            found[None, int(match[2])] = match[1].decode("ascii")
    return found
