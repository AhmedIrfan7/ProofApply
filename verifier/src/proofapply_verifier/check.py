"""Decides whether a repository proves that a technology was really used."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import PurePosixPath

from .authorship import Authorship, Candidate, Role, Spot, check_authorship
from .comments import strip_comments
from .files import (
    JAVASCRIPT,
    MANIFESTS,
    NOTEBOOK,
    PYTHON,
    TEXT,
    is_generated,
    is_test,
    own_files,
    suffix,
)
from .gitrepo import File, Repo
from .jssource import analyse_script
from .notebook import CodeLine, UnreadableNotebookError, read_notebook
from .pysource import UnreadableSourceError, UseKind, analyse
from .technologies import Sign, Technology, find_technology
from .unused import leftovers

# Files in which we can trace what an imported package is used for.
_IMPORTING = PYTHON | JAVASCRIPT | NOTEBOOK
_MAX_EVIDENCE = 20
_MAX_MENTIONS = 10
_MAX_SIGNS_IN_A_FILE = 40


class Verdict(StrEnum):
    VERIFIED = "verified"
    REVIEW = "check this yourself"
    UNSUPPORTED = "unsupported"
    UNCHECKED = "could not check"


class Reason(StrEnum):
    USED = "imported and used in code"
    OTHER_AUTHOR = "used, but the history shows someone else wrote it"
    HISTORY_MISSING = "used, but the history needed to check the author could not be read"
    NOT_IN_HISTORY = "used, but none of the commits match this person's addresses"
    LEFTOVER = "used, but only in files that nothing in the project loads"
    NOT_USED = "imported, but never used"
    MENTIONED = "only named in documents or dependency lists"
    NOT_FOUND = "not found"
    SAME_NAME = "a file in the repository has the same name as the package"
    STAR_IMPORT = "imported with *, so its use cannot be traced"
    UNCLEAR = "loaded in JavaScript, but we could not tell how it is used"
    UNREAD_FILES = "some files that may use it could not be read"
    RUNS_WITHOUT_IMPORT = "often used without importing it, so code cannot rule it out"


@dataclass(frozen=True)
class Evidence:
    """A place that proves the claim. In a notebook, lines are counted inside the cell."""

    path: str
    cell: int | None
    line: int
    end_line: int
    kind: UseKind
    symbol: str
    fingerprint: str
    link: str | None
    in_tests: bool
    by_candidate: bool | None = None
    unused: bool = False
    """Whether nothing in the project loads this file."""


@dataclass(frozen=True)
class _Proof:
    path: str
    code: tuple[CodeLine, ...]
    kind: UseKind
    symbol: str

    @property
    def spot(self) -> Spot:
        return self.code[0].cell, self.code[0].line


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
    return check_technologies(repo, [technology], candidate)[0]


def check_technologies(
    repo: Repo, technologies: Sequence[str], candidate: Candidate | None = None
) -> list[TechnologyResult]:
    """The same for many technologies, but every file is read only once."""
    scans = [_Scan(repo, find_technology(name)) for name in technologies]
    _read(repo, scans)
    return [_conclude(repo, scan, candidate) for scan in scans]


def _conclude(repo: Repo, scan: _Scan, candidate: Candidate | None) -> TechnologyResult:
    tech = scan.tech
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

    unused = leftovers(repo)
    verdict, reason = Verdict.VERIFIED, Reason.USED
    if all(proof.path in unused for proof in scan.proof):
        verdict, reason = Verdict.REVIEW, Reason.LEFTOVER
    authorship: Authorship | None = None
    own_lines: set[tuple[str, Spot]] | None = None
    if candidate is not None:
        lines: dict[str, dict[Spot, str]] = {}
        for proof in scan.proof:
            lines.setdefault(proof.path, {})[proof.spot] = proof.code[0].text.strip()
        authorship, own_lines = check_authorship(repo, lines, candidate)
        if authorship.role is Role.NOT_AUTHOR:
            # They may have written it, if a teammate only laid out the lines in a new way.
            verdict = Verdict.REVIEW if authorship.commits else Verdict.UNSUPPORTED
            reason = Reason.OTHER_AUTHOR
        elif authorship.role is Role.UNKNOWN:
            verdict, reason = Verdict.UNCHECKED, Reason.HISTORY_MISSING
            own_lines = None
        elif authorship.role is Role.NOT_FOUND:
            verdict, reason = Verdict.UNCHECKED, Reason.NOT_IN_HISTORY
            own_lines = None

    evidence = [
        Evidence(
            path=proof.path,
            cell=proof.code[0].cell,
            line=proof.code[0].line,
            end_line=proof.code[-1].line,
            kind=proof.kind,
            symbol=proof.symbol,
            fingerprint=_fingerprint(proof.code),
            link=repo.link(proof.path, proof.code[0].file_line, proof.code[-1].file_line),
            in_tests=is_test(proof.path),
            by_candidate=None if own_lines is None else (proof.path, proof.spot) in own_lines,
            unused=proof.path in unused,
        )
        for proof in scan.proof
    ]
    evidence.sort(key=_strength)
    return replace(
        result,
        verdict=verdict,
        reason=reason,
        evidence=tuple(evidence[:_MAX_EVIDENCE]),
        evidence_total=len(evidence),
        only_in_tests=all(item.in_tests or item.unused for item in evidence),
        authorship=authorship,
    )


def _fingerprint(code: Sequence[CodeLine]) -> str:
    text = "\n".join(line.text for line in code)
    return hashlib.sha256(text.encode("utf-8", "surrogateescape")).hexdigest()


def _strength(item: Evidence) -> tuple[bool, bool, bool, bool, str, int, int]:
    """Best evidence first: the candidate's own working code, outside tests."""
    weaker_kind = item.kind is UseKind.REFERENCE
    return (
        item.unused,
        item.by_candidate is False,
        item.in_tests,
        weaker_kind,
        item.path,
        item.cell or 0,
        item.line,
    )


def _read(repo: Repo, scans: Sequence[_Scan]) -> None:
    files = [file for file in own_files(repo.files()) if not is_generated(file.path)]
    paths = {file.path for file in files}
    readers: dict[str, list[_Scan]] = {}
    wanted: list[File] = []
    for file in files:
        found = [scan for scan in scans if scan.wants(file.path)]
        if not found:
            continue
        limits = repo.limits
        is_notebook = suffix(file.path) in NOTEBOOK
        if file.size <= (limits.max_notebook_bytes if is_notebook else limits.max_file_bytes):
            readers[file.path] = found
            wanted.append(file)
        elif suffix(file.path) in _IMPORTING:
            for scan in found:
                scan.unread.append(file.path)
    for file, content in repo.read(wanted):
        for scan in readers[file.path]:
            scan.look(file.path, content, paths)


class _Scan:
    """What one technology left behind in the repository."""

    def __init__(self, repo: Repo, tech: Technology) -> None:
        self.repo = repo
        self.tech = tech
        self.proof: list[_Proof] = []
        self.imported = False
        self.same_name = False
        self.star_import = False
        self.unclear = False
        self.mentions: list[Mention] = []
        self.unread: list[str] = []

        self._tops = {name.partition(".")[0] for name in tech.imports}
        # "from a.b import c" names a.b.c without writing it out, so look for a.b as well.
        parents = {name.rpartition(".")[0] for name in tech.imports} - {""}
        names = "|".join(re.escape(name) for name in (*tech.imports, *sorted(parents)))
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

    def wants(self, path: str) -> bool:
        return (
            suffix(path) in _IMPORTING | TEXT
            or PurePosixPath(path).name.lower() in MANIFESTS
            or any(sign.path.search(path.lower()) for sign in self.tech.signs)
        )

    def look(self, path: str, content: bytes, paths: set[str]) -> None:
        kind = suffix(path)
        if kind in PYTHON:
            self._scan_python(path, content, paths)
        elif kind in NOTEBOOK:
            self._scan_notebook(path, content, paths)
        elif kind in JAVASCRIPT:
            self._scan_script(path, content)
        elif kind in TEXT or PurePosixPath(path).name.lower() in MANIFESTS:
            self._scan_text(path, content)
        for sign in self.tech.signs:
            if sign.path.search(path.lower()):
                self._scan_signs(path, content, sign)

    def _scan_signs(self, path: str, content: bytes, sign: Sign) -> None:
        text = content.decode("utf-8", "surrogateescape")
        if suffix(path) in NOTEBOOK:
            try:
                programs = read_notebook(content).programs
            except (UnreadableNotebookError, UnreadableSourceError):
                return
            lines = [line for program in programs for line in program if line.text.strip()]
            code = [line.text.partition("#")[0] for line in lines]
        else:
            rows = text.split("\n")
            lines = [CodeLine(row, None, n, n) for n, row in enumerate(rows, start=1)]
            try:
                code = list(strip_comments(path, text).lines)
            except ValueError:
                return
        found = [
            line for line, row in zip(lines, code, strict=True) if row and sign.line.search(row)
        ]
        if len(found) >= sign.least:
            self.proof += [
                _Proof(path, (line,), UseKind.WRITTEN, self.tech.name)
                for line in found[:_MAX_SIGNS_IN_A_FILE]
            ]

    def _scan_script(self, path: str, content: bytes) -> None:
        if not (self._npm_text and self._npm_text.search(content)):
            return
        text = content.decode("utf-8", "surrogateescape")
        report = analyse_script(path, text, self.tech.npm)
        self.imported |= report.has_unused_import
        self.unclear |= report.is_unclear
        lines = text.split("\n")
        seen: set[int] = set()
        for use in report.uses:
            if use.line not in seen:
                seen.add(use.line)
                code = (CodeLine(lines[use.line - 1], None, use.line, use.line),)
                self.proof.append(_Proof(path, code, use.kind, use.symbol))

    def _names_package(self, content: bytes) -> bool:
        return any(top.encode() in content for top in self._tops)

    def _scan_python(self, path: str, content: bytes, paths: set[str]) -> None:
        if not self._names_package(content):
            return
        text = content.decode("utf-8", "surrogateescape")
        lines = [CodeLine(line, None, n, n) for n, line in enumerate(text.split("\n"), start=1)]
        try:
            self._scan_program(path, content, lines, paths)
        except UnreadableSourceError:
            self.unread.append(path)

    def _scan_notebook(self, path: str, content: bytes, paths: set[str]) -> None:
        if not self._names_package(content):
            return
        try:
            notebook = read_notebook(content)
            for program in notebook.programs:
                source = "\n".join(line.text for line in program)
                self._scan_program(path, source, program, paths)
        except (UnreadableNotebookError, UnreadableSourceError):
            if self._import_text.search(content):
                self.unread.append(path)
            return
        if any(self._names_package(cell.encode("utf-8", "replace")) for cell in notebook.broken):
            self.unread.append(path)
        for note in notebook.notes:
            self._add_mention(path, note.file_line, note.text.encode("utf-8", "replace"))

    def _scan_program(
        self, path: str, source: bytes | str, lines: Sequence[CodeLine], paths: set[str]
    ) -> None:
        report = analyse(source, self.tech.imports)
        if not report.import_lines and not report.uses:
            return
        if any(_is_shadowed(path, top, paths) for top in self._tops):
            self.same_name = True
            return
        self.imported = True
        self.star_import |= report.has_star_import
        seen: set[int] = set()
        for use in report.uses:
            if use.kind.is_proof and use.line not in seen:
                seen.add(use.line)
                code = tuple(lines[use.line - 1 : use.end_line])
                self.proof.append(_Proof(path, code, use.kind, use.symbol))

    def _scan_text(self, path: str, content: bytes) -> None:
        for number, line in enumerate(content.split(b"\n"), start=1):
            self._add_mention(path, number, line)

    def _add_mention(self, path: str, line: int, text: bytes) -> None:
        if len(self.mentions) < _MAX_MENTIONS and self._mention.search(text):
            self.mentions.append(Mention(path, line))

    def explain_missing(self) -> tuple[Verdict, Reason]:
        """Never say "unsupported" about something we did not manage to look at."""
        if self.unread:
            return Verdict.UNCHECKED, Reason.UNREAD_FILES
        if self.unclear:
            return Verdict.UNCHECKED, Reason.UNCLEAR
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


def _is_shadowed(path: str, package: str, paths: set[str]) -> bool:
    """Whether ``import package`` in this file could load a local file instead."""
    for folder in PurePosixPath(path).parents:
        if str(folder / "__init__.py") in paths:
            continue  # Inside a package, so Python does not look for imports here.
        for local in (folder / f"{package}.py", folder / package / "__init__.py"):
            if str(local) in paths and str(local) != path:
                return True
    return False
