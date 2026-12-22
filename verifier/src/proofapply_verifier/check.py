"""Decides whether a repository proves that a technology was really used."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import PurePosixPath

from .authorship import Authorship, Candidate, Role, check_authorship
from .gitrepo import File, Repo
from .pysource import UnreadableSourceError, Use, UseKind, analyse
from .technologies import Technology, find_technology

_PYTHON = {".py", ".pyw"}
_JAVASCRIPT = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".vue", ".svelte"}
_NOTEBOOK = {".ipynb"}
_CODE = _PYTHON | _JAVASCRIPT | _NOTEBOOK
_TEXT = {".md", ".rst", ".txt"}
_MANIFESTS = {"pyproject.toml", "setup.cfg", "pipfile", "package.json", "environment.yml"}

# Installed packages that were committed by mistake. They use themselves, so counting
# them would "prove" everything the candidate ever installed.
_INSTALLED = {
    ".nox",
    ".tox",
    ".venv",
    "__pypackages__",
    "dist-packages",
    "node_modules",
    "site-packages",
    "venv",
}

_MAX_EVIDENCE = 20
_MAX_MENTIONS = 10


class Verdict(StrEnum):
    VERIFIED = "verified"
    UNSUPPORTED = "unsupported"
    UNCHECKED = "could not check"


class Reason(StrEnum):
    USED = "imported and used in code"
    OTHER_AUTHOR = "used, but the history shows someone else wrote it"
    HISTORY_MISSING = "used, but the history needed to check the author is missing"
    NOT_IN_HISTORY = "used, but none of the commits match this person's addresses"
    NOT_USED = "imported, but never used"
    MENTIONED = "only named in documents or dependency lists"
    NOT_FOUND = "not found"
    SAME_NAME = "a file in the repository has the same name as the package"
    STAR_IMPORT = "imported with *, so its use cannot be traced"
    UNREAD_FILES = "some files that may use it could not be read"
    RUNS_WITHOUT_IMPORT = "often used without importing it, so code cannot rule it out"


@dataclass(frozen=True)
class Evidence:
    path: str
    line: int
    end_line: int
    kind: UseKind
    symbol: str
    fingerprint: str
    link: str | None
    in_tests: bool
    by_candidate: bool | None = None


@dataclass(frozen=True)
class Mention:
    path: str
    line: int


@dataclass(frozen=True)
class TechnologyResult:
    technology: str
    commit: str
    verdict: Verdict
    reason: Reason
    evidence: tuple[Evidence, ...] = ()
    evidence_total: int = 0
    only_in_tests: bool = False
    authorship: Authorship | None = None
    mentions: tuple[Mention, ...] = ()
    unread: tuple[str, ...] = ()


def check_technology(
    repo: Repo, technology: str, candidate: Candidate | None = None
) -> TechnologyResult:
    """Check the claim "used <technology>" and, with a candidate, who wrote that code."""
    tech = find_technology(technology)
    scan = _Scan(repo, tech)
    scan.run()

    verdict, reason = scan.explain_missing()
    result = TechnologyResult(
        technology=tech.name,
        commit=repo.commit,
        verdict=verdict,
        reason=reason,
        mentions=tuple(scan.mentions),
        unread=tuple(scan.unread),
    )
    if not scan.proof:
        return result

    verdict, reason = Verdict.VERIFIED, Reason.USED
    authorship: Authorship | None = None
    own_lines: set[tuple[str, int]] | None = None
    if candidate is not None:
        lines: dict[str, list[int]] = {}
        for path, use, _ in scan.proof:
            lines.setdefault(path, []).append(use.line)
        authorship, own_lines = check_authorship(repo, lines, candidate)
        if authorship.role is Role.NOT_AUTHOR:
            verdict, reason = Verdict.UNSUPPORTED, Reason.OTHER_AUTHOR
        elif authorship.role is Role.UNKNOWN:
            verdict, reason = Verdict.UNCHECKED, Reason.HISTORY_MISSING
            own_lines = None
        elif authorship.role is Role.NOT_FOUND:
            verdict, reason = Verdict.UNCHECKED, Reason.NOT_IN_HISTORY
            own_lines = None

    evidence = [
        Evidence(
            path=path,
            line=use.line,
            end_line=use.end_line,
            kind=use.kind,
            symbol=use.symbol,
            fingerprint=fingerprint,
            link=repo.link(path, use.line, use.end_line),
            in_tests=_is_test(path),
            by_candidate=None if own_lines is None else (path, use.line) in own_lines,
        )
        for path, use, fingerprint in scan.proof
    ]
    evidence.sort(key=_strength)
    return replace(
        result,
        verdict=verdict,
        reason=reason,
        evidence=tuple(evidence[:_MAX_EVIDENCE]),
        evidence_total=len(evidence),
        only_in_tests=all(item.in_tests for item in evidence),
        authorship=authorship,
    )


def _strength(item: Evidence) -> tuple[bool, bool, bool, str, int]:
    """Best evidence first: the candidate's own working code, outside tests."""
    weaker_kind = item.kind is UseKind.REFERENCE
    return (item.by_candidate is False, item.in_tests, weaker_kind, item.path, item.line)


class _Scan:
    """One pass over the repository, looking for one technology."""

    def __init__(self, repo: Repo, tech: Technology) -> None:
        self.repo = repo
        self.tech = tech
        self.proof: list[tuple[str, Use, str]] = []
        self.imported = False
        self.same_name = False
        self.star_import = False
        self.mentions: list[Mention] = []
        self.unread: list[str] = []

        names = "|".join(re.escape(name) for name in tech.imports)
        self._import_text = re.compile(rf"\b(?:import|from)\s+(?:{names})\b".encode())
        packages = "|".join(re.escape(name) for name in tech.npm)
        self._npm_text = (
            re.compile(rf"""\b(?:from|import|require)\s*\(?\s*["'`](?:{packages})["'`/]""".encode())
            if packages
            else None
        )
        words = {tech.name, *tech.aliases, *tech.imports, *tech.npm}
        listed = "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))
        self._mention = re.compile(rf"(?<![\w-])(?:{listed})(?![\w-])".encode(), re.IGNORECASE)

    def run(self) -> None:
        files = _own_files(self.repo.files())
        paths = {file.path for file in files}
        wanted: list[File] = []
        for file in files:
            if not _is_relevant(file.path):
                continue
            if file.size <= self.repo.limits.max_file_bytes:
                wanted.append(file)
            elif _suffix(file.path) in _CODE:
                self.unread.append(file.path)
        for file, content in self.repo.read(wanted):
            suffix = _suffix(file.path)
            if suffix in _PYTHON:
                self._scan_python(file.path, content, paths)
            elif suffix in _NOTEBOOK:
                if self._import_text.search(content):
                    self.unread.append(file.path)
            elif suffix in _JAVASCRIPT:
                if self._npm_text and self._npm_text.search(content):
                    self.unread.append(file.path)
            else:
                self._scan_text(file.path, content)

    def _scan_python(self, path: str, content: bytes, paths: set[str]) -> None:
        tops = {name.partition(".")[0] for name in self.tech.imports}
        if not any(top.encode() in content for top in tops):
            return
        try:
            report = analyse(content, self.tech.imports)
        except UnreadableSourceError:
            self.unread.append(path)
            return
        if not report.import_lines and not report.uses:
            return
        if any(_is_shadowed(path, top, paths) for top in tops):
            self.same_name = True
            return
        self.imported = True
        self.star_import |= report.has_star_import
        lines = content.split(b"\n")
        seen: set[int] = set()
        for use in report.uses:
            if use.kind.is_proof and use.line not in seen:
                seen.add(use.line)
                code = b"\n".join(lines[use.line - 1 : use.end_line])
                self.proof.append((path, use, hashlib.sha256(code).hexdigest()))

    def _scan_text(self, path: str, content: bytes) -> None:
        for number, line in enumerate(content.split(b"\n"), start=1):
            if len(self.mentions) >= _MAX_MENTIONS:
                return
            if self._mention.search(line):
                self.mentions.append(Mention(path, number))

    def explain_missing(self) -> tuple[Verdict, Reason]:
        """Never say "unsupported" about something we did not manage to look at."""
        if self.unread:
            return Verdict.UNCHECKED, Reason.UNREAD_FILES
        if self.same_name:
            return Verdict.UNCHECKED, Reason.SAME_NAME
        if self.star_import:
            return Verdict.UNCHECKED, Reason.STAR_IMPORT
        if self.tech.runs_without_import and (self.imported or self.mentions):
            return Verdict.UNCHECKED, Reason.RUNS_WITHOUT_IMPORT
        if self.imported:
            return Verdict.UNSUPPORTED, Reason.NOT_USED
        if self.mentions:
            return Verdict.UNSUPPORTED, Reason.MENTIONED
        return Verdict.UNSUPPORTED, Reason.NOT_FOUND


def _suffix(path: str) -> str:
    return PurePosixPath(path).suffix.lower()


def _is_relevant(path: str) -> bool:
    name = PurePosixPath(path).name.lower()
    return _suffix(path) in _CODE | _TEXT or name in _MANIFESTS


def _own_files(files: Sequence[File]) -> list[File]:
    """Leave out installed packages, including virtual environments with unusual names."""
    environments = {
        str(PurePosixPath(file.path).parent)
        for file in files
        if PurePosixPath(file.path).name == "pyvenv.cfg"
    }

    def is_own(path: str) -> bool:
        parents = PurePosixPath(path).parents
        return not (
            _INSTALLED.intersection(part.lower() for part in PurePosixPath(path).parts[:-1])
            or any(str(parent) in environments for parent in parents)
        )

    return [file for file in files if is_own(file.path)]


def _is_shadowed(path: str, package: str, paths: Iterable[str]) -> bool:
    """Whether ``import package`` in this file could load a local file instead."""
    paths = paths if isinstance(paths, set) else set(paths)
    for folder in PurePosixPath(path).parents:
        if str(folder / "__init__.py") in paths:
            continue  # Inside a package, so Python does not look for imports here.
        for local in (folder / f"{package}.py", folder / package / "__init__.py"):
            if str(local) in paths and str(local) != path:
                return True
    return False


def _is_test(path: str) -> bool:
    parts = PurePosixPath(path.lower())
    name = parts.name
    return (
        bool({"test", "tests"}.intersection(parts.parts[:-1]))
        or name.startswith("test_")
        or name.endswith("_test.py")
        or name == "conftest.py"
    )
