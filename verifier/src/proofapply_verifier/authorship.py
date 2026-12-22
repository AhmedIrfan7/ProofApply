"""Works out how much of the evidence a person wrote.

Git lets anyone type any author name or email, so this shows what the history says.
It is not proof of identity. The web app has to supply emails that GitHub verified.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from enum import StrEnum

from .gitrepo import Repo

# Starting point only. To be tuned on ClaimBench.
BUILT_SHARE = 0.5
_GIT_PROCESSES = 4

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


def check_authorship(
    repo: Repo, evidence: Mapping[str, Iterable[int]], candidate: Candidate
) -> tuple[Authorship, set[tuple[str, int]]]:
    """Compare a candidate with the history of the evidence.

    ``evidence`` maps each file to the lines that prove the claim. Also returns the
    evidence lines that the candidate wrote.
    """
    if repo.is_shallow:
        return Authorship(Role.UNKNOWN), set()

    commits: dict[str, str] = {}
    line_commits: dict[tuple[str, int], str] = {}
    with ThreadPoolExecutor(max_workers=_GIT_PROCESSES) as pool:
        histories = pool.map(lambda path: _file_commits(repo, path), evidence)
        blames = pool.map(lambda item: _blame(repo, item[0], set(item[1])), evidence.items())
        for path, history, blame in zip(evidence, histories, blames, strict=True):
            commits.update(history)
            line_commits.update({(path, line): commit for line, commit in blame.items()})

    unknown = sorted(set(line_commits.values()) - commits.keys())
    emails = commits | _commit_emails(repo, unknown)

    own_commits = sum(candidate.wrote(email) for email in commits.values())
    own_lines = {place for place, commit in line_commits.items() if candidate.wrote(emails[commit])}
    if not own_commits and not own_lines:
        # Someone missing from the whole history probably commits with an address we were
        # not given. That is no reason to say that another person did the work.
        role = Role.NOT_AUTHOR if _appears_in(repo, candidate) else Role.NOT_FOUND
    elif _share(own_commits, len(commits)) and _share(len(own_lines), len(line_commits)):
        role = Role.BUILT
    else:
        role = Role.CONTRIBUTED
    result = Authorship(role, own_commits, len(commits), len(own_lines), len(line_commits))
    return result, own_lines


def _appears_in(repo: Repo, candidate: Candidate) -> bool:
    emails = _parse_emails(repo.git("log", "--no-mailmap", _FORMAT, repo.commit))
    return any(candidate.wrote(email) for email in set(emails.values()))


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


def _file_commits(repo: Repo, path: str) -> dict[str, str]:
    output = repo.git(
        "log", "--no-mailmap", "--no-merges", "--follow", _FORMAT, repo.commit, "--", path
    )
    return _parse_emails(output)


def _commit_emails(repo: Repo, commits: list[str]) -> dict[str, str]:
    if not commits:
        return {}
    wanted = "".join(f"{commit}\n" for commit in commits).encode("ascii")
    return _parse_emails(
        repo.git("log", "--no-mailmap", "--no-walk=unsorted", _FORMAT, "--stdin", stdin=wanted)
    )


def _blame(repo: Repo, path: str, lines: set[int]) -> dict[int, str]:
    """The commit that last changed each line. Author names come from the commit itself."""
    # Very long argument lists fail, so past this size we ask about the whole file.
    ranges = [f"-L{line},{line}" for line in sorted(lines)] if len(lines) <= 1000 else []
    output = repo.git("blame", "--porcelain", "-w", *ranges, repo.commit, "--", path)
    found: dict[int, str] = {}
    for row in output.split(b"\n"):
        # Code lines start with a tab, so file contents can never look like a header.
        match = _BLAME_HEADER.fullmatch(row)
        if match:
            found[int(match[2])] = match[1].decode("ascii")
    return {line: commit for line, commit in found.items() if line in lines}
