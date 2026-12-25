"""Splits a repository into small pieces and finds the ones that fit a claim.

A hit is a place to look, never proof. Whether the code really does what a claim says
is decided later.
"""

from __future__ import annotations

import ast
import math
import re
import warnings
from collections import Counter, defaultdict
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from pathlib import PurePosixPath
from typing import TypedDict

from .comments import Stripped, strip_comments
from .files import (
    C_LIKE,
    CODE,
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
from .jssource import imported_packages
from .notebook import CodeLine, UnreadableNotebookError, read_notebook
from .pysource import LONE_CARRIAGE_RETURN, imported_names
from .unused import leftovers

_SETTINGS = {".cfg", ".html", ".ini", ".json", ".sh", ".sql", ".tf", ".toml", ".yaml", ".yml"}
_SETTINGS_NAMES = MANIFESTS | {"dockerfile", "makefile", "procfile"}

_MAX_TEXT_BYTES = 200_000
_MAX_PIECE_LINES = 40
_MAX_LENGTH = 2
"""Long code scores lower, but from twice the average on not more so. We show only the part of
a long function that fits a claim best, so the rest of it does no harm."""
_DATA_SHARE = 5
"""One of this many results may be JSON, as long as there is other code to show."""
_HEADING = re.compile(r"#{1,6}\s")


class PieceKind(StrEnum):
    CODE = "code"
    SETTINGS = "settings"
    DOCS = "docs"


@dataclass(frozen=True)
class Piece:
    """A function, a class, or a few lines that belong together."""

    path: str
    cell: int | None
    line: int
    end_line: int
    kind: PieceKind
    name: str | None
    text: str
    link: str | None
    in_tests: bool
    uses: tuple[str, ...] = ()
    """Imported things this code names, such as ``langgraph.graph.StateGraph``."""
    code: str = ""
    """``text`` without comments and other words for people. Empty for docs, because they are
    never evidence."""
    text_lines: frozenset[int] = frozenset()
    """Lines of ``code`` that do nothing, because they hold only text, types or imports."""
    unused: bool = False
    """Whether the file is a leftover that nothing loads."""

    @property
    def works(self) -> bool:
        """Whether this is a part of the program, and not of its tests or a leftover."""
        return not self.in_tests and not self.unused


@dataclass(frozen=True)
class Hit:
    piece: Piece
    score: float


@dataclass
class _Span:
    name: str | None
    first: int
    last: int
    nodes: list[ast.stmt] = field(default_factory=list)


class Index:
    def __init__(self, commit: str, pieces: Sequence[Piece], unread: Sequence[str]) -> None:
        self.commit = commit
        self.pieces = tuple(pieces)
        self.unread = tuple(unread)
        self._found: defaultdict[str, list[tuple[int, float]]] = defaultdict(list)
        self._lengths: list[float] = []
        for number, piece in enumerate(self.pieces):
            words = _weighted_words(piece)
            self._lengths.append(sum(words.values()))
            for word, weight in words.items():
                self._found[word].append((number, weight))
        self._average = sum(self._lengths) / len(self._lengths) if self._lengths else 1.0

    def search(self, text: str, *, limit: int = 10, include_docs: bool = False) -> list[Hit]:
        """The pieces that share the most telling words with ``text``, best first (BM25)."""
        scores: defaultdict[int, float] = defaultdict(float)
        for word in sorted(set(split_words(text))):
            found = self._found.get(word, [])
            rarity = math.log(1 + (len(self.pieces) - len(found) + 0.5) / (len(found) + 0.5))
            for number, weight in found:
                length = 0.25 + 0.75 * min(self._lengths[number] / self._average, _MAX_LENGTH)
                scores[number] += rarity * weight * 2.2 / (weight + 1.2 * length)
        about_tests = is_about_tests(text)
        hits = [
            Hit(piece, score * (1.0 if piece.works or (about_tests and piece.in_tests) else 0.5))
            for piece, score in ((self.pieces[number], score) for number, score in scores.items())
            if include_docs or piece.kind is not PieceKind.DOCS
        ]
        hits.sort(key=lambda hit: (-hit.score, hit.piece.path, hit.piece.cell or 0, hit.piece.line))
        return _data_last(hits, max(1, limit // _DATA_SHARE))[:limit]


def _data_last(hits: Sequence[Hit], places: int) -> list[Hit]:
    """Move most JSON behind the code. A file full of texts matches every claim about texts."""
    first: list[Hit] = []
    later: list[Hit] = []
    for hit in hits:
        is_data = suffix(hit.piece.path) == ".json"
        places -= is_data
        (later if is_data and places < 0 else first).append(hit)
    return first + later


def build_index(repo: Repo) -> Index:
    pieces: list[Piece] = []
    unread: list[str] = []
    wanted: list[File] = []
    for file in own_files(repo.files()):
        if _kind(file.path) is None:
            continue
        if file.size <= _size_limit(repo, file.path):
            wanted.append(file)
        else:
            unread.append(file.path)
    for file, content in repo.read(wanted):
        ending = suffix(file.path)
        try:
            if ending in PYTHON:
                pieces += list(_python_pieces(repo, file.path, content))
            elif ending in NOTEBOOK:
                pieces += list(_notebook_pieces(repo, file.path, content))
            elif ending in JAVASCRIPT | C_LIKE:
                pieces += list(_brace_pieces(repo, file.path, content))
            else:
                pieces += list(_text_pieces(repo, file.path, content))
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            unread.append(file.path)
    unused = leftovers(repo)
    pieces = [replace(piece, unused=piece.path in unused) for piece in pieces]
    return Index(repo.commit, pieces, unread)


def _kind(path: str) -> PieceKind | None:
    name = PurePosixPath(path).name.lower()
    if is_generated(path):
        return None
    if suffix(path) in CODE:
        return PieceKind.CODE
    if suffix(path) in _SETTINGS or name in _SETTINGS_NAMES or name.startswith("dockerfile."):
        return PieceKind.SETTINGS
    if name.startswith("requirements") and suffix(path) == ".txt":
        return PieceKind.SETTINGS
    return PieceKind.DOCS if suffix(path) in TEXT else None


def _size_limit(repo: Repo, path: str) -> int:
    if suffix(path) in NOTEBOOK:
        return repo.limits.max_notebook_bytes
    if suffix(path) in CODE:
        return repo.limits.max_file_bytes
    return min(_MAX_TEXT_BYTES, repo.limits.max_file_bytes)


# Python files


def _python_pieces(repo: Repo, path: str, content: bytes) -> Iterator[Piece]:
    if LONE_CARRIAGE_RETURN.search(content):
        raise ValueError("The file mixes line endings")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        tree = ast.parse(content)
    imports: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import | ast.ImportFrom):
            imports.update(imported_names(node))
    text = content.decode("utf-8", "surrogateescape")
    lines = text.split("\n")
    stripped = strip_comments(path, text)
    body = tree.body
    spans: list[tuple[PieceKind, _Span]] = []
    if ast.get_docstring(tree, clean=False) is not None:
        # The text at the top of a file describes the code. It is not code itself.
        spans.append((PieceKind.DOCS, _Span(None, body[0].lineno, body[0].end_lineno or 1)))
        body = body[1:]
    spans += [(PieceKind.CODE, span) for span in _spans(body, None, None)]
    for kind, span in spans:
        used = {
            imports[node.id]
            for statement in span.nodes
            for node in ast.walk(statement)
            if isinstance(node, ast.Name) and node.id in imports
        }
        yield Piece(
            path=path,
            cell=None,
            line=span.first,
            end_line=span.last,
            kind=kind,
            name=span.name,
            text="\n".join(lines[span.first - 1 : span.last]),
            link=repo.link(path, span.first, span.last),
            in_tests=is_test(path),
            uses=tuple(sorted(used)),
            **_code(kind, stripped, span.first, span.last),
        )


class _Code(TypedDict):
    code: str
    text_lines: frozenset[int]


def _code(kind: PieceKind, stripped: Stripped, first: int, last: int) -> _Code:
    if kind is PieceKind.DOCS:
        return {"code": "", "text_lines": frozenset()}
    return {
        "code": "\n".join(stripped.lines[first - 1 : last]),
        "text_lines": stripped.text_lines.intersection(range(first, last + 1)),
    }


def _spans(body: Sequence[ast.stmt], name: str | None, header: int | None) -> Iterator[_Span]:
    """One span for each function, and one for each run of other statements.

    Imports are left out, because an import proves nothing. ``header`` is the line where
    the class around ``body`` starts.
    """
    group = None if header is None else _Span(name, header, max(header, _first(body[0]) - 1))
    for node in body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            if group:
                yield group
            group = None
            inner = f"{name}.{node.name}" if name else node.name
            if isinstance(node, ast.ClassDef):
                yield from _spans(node.body, inner, _first(node))
            else:
                yield _Span(inner, _first(node), node.end_lineno or node.lineno, [node])
        elif not isinstance(node, ast.Import | ast.ImportFrom):
            last = node.end_lineno or node.lineno
            if group and last - group.first >= _MAX_PIECE_LINES:
                yield group
                group = None
            group = group or _Span(name, node.lineno, last)
            group.last = last
            group.nodes.append(node)
    if group:
        yield group


def _first(node: ast.stmt) -> int:
    """The first line, counting decorators."""
    decorators: list[ast.expr] = getattr(node, "decorator_list", [])
    return min([node.lineno, *(item.lineno for item in decorators)])


# Everything else


def _notebook_pieces(repo: Repo, path: str, content: bytes) -> Iterator[Piece]:
    try:
        notebook = read_notebook(content)
    except UnreadableNotebookError as error:
        raise ValueError(str(error)) from error
    cells: defaultdict[tuple[int | None, PieceKind], list[CodeLine]] = defaultdict(list)
    for program in notebook.programs:
        for line in program:
            cells[line.cell, PieceKind.CODE].append(line)
    for line in notebook.notes:
        cells[line.cell, PieceKind.DOCS].append(line)
    for (cell, kind), lines in cells.items():
        if any(line.text.strip() for line in lines):
            text = "\n".join(line.text for line in lines)
            code = (
                strip_comments(path, text) if kind is PieceKind.CODE else Stripped((), frozenset())
            )
            yield Piece(
                path=path,
                cell=cell,
                line=lines[0].line,
                end_line=lines[-1].line,
                kind=kind,
                name=None,
                text=text,
                link=repo.link(path, lines[0].file_line, lines[-1].file_line),
                in_tests=is_test(path),
                code="\n".join(code.lines),
                text_lines=frozenset(n + lines[0].line - 1 for n in code.text_lines),
            )


_NAMED = re.compile(
    r"\b(?:class|enum|fn|fun|func|function|impl|interface|object|record|struct|trait)\b\s*"
    r"(?:<[^>\n]*>\s*)?(?:\([^()\n]*\)\s*)?([A-Za-z_$][\w$]*)"
    r"|\b(?:const|let|var)\s+([\w$]+)\s*(?::[^=\n]+)?=\s*(?:async\b\s*)?(?:function\b|\(|[\w$]+\s*=>)"
    # A method, such as "public static int add(int a) {" or "async load() {".
    r"|^[ \t]*(?!(?:if|for|while|switch|catch|return|else|new)\b)(?:[\w<>\[\],.*&:~]+[ \t]+)*"
    r"([A-Za-z_$][\w$]*)\s*\([^;{}()]*\)[^;{}()=\n]*\{",
    re.MULTILINE,
)


_WORD = re.compile(r"(?<![\w$.])[A-Za-z_$][\w$]*")


def _brace_pieces(repo: Repo, path: str, content: bytes) -> Iterator[Piece]:
    """Cuts where a block ends, so that a function stays in one piece if it fits."""
    text = content.decode("utf-8", "surrogateescape")
    lines = text.split("\n")
    stripped = strip_comments(path, text)
    depths = []
    depth = 0
    for line in stripped.bare:
        depth += sum(line.count(sign) for sign in "{([") - sum(line.count(sign) for sign in "})]")
        depths.append(depth)
    imports = imported_packages("\n".join(stripped.lines)) if suffix(path) in JAVASCRIPT else {}
    start = 0
    while start < len(lines):
        end = _best_end(depths, start)
        code = "\n".join(stripped.bare[start:end])
        if code.strip():
            names = _NAMED.search(code)
            yield Piece(
                path=path,
                cell=None,
                line=start + 1,
                end_line=end,
                kind=PieceKind.CODE,
                name=next(filter(None, names.groups()), None) if names else None,
                text="\n".join(lines[start:end]),
                link=repo.link(path, start + 1, end),
                in_tests=is_test(path),
                uses=tuple(
                    sorted({imports[word] for word in _WORD.findall(code) if word in imports})
                ),
                **_code(PieceKind.CODE, stripped, start + 1, end),
            )
        start = end


def _best_end(depths: Sequence[int], start: int) -> int:
    """The last line of those where the fewest blocks are open."""
    ends = range(start + 1, min(start + _MAX_PIECE_LINES, len(depths)) + 1)
    return min(ends, key=lambda end: (depths[end - 1], -end))


def _text_pieces(repo: Repo, path: str, content: bytes) -> Iterator[Piece]:
    kind = _kind(path) or PieceKind.DOCS
    text = content.decode("utf-8", "surrogateescape")
    lines = text.split("\n")
    stripped = (
        strip_comments(path, text) if kind is not PieceKind.DOCS else Stripped((), frozenset())
    )
    start = 0
    for end in range(1, len(lines) + 1):
        at_heading = kind is PieceKind.DOCS and end < len(lines) and _HEADING.match(lines[end])
        if end < len(lines) and end - start < _MAX_PIECE_LINES and not at_heading:
            continue
        if any(line.strip() for line in lines[start:end]):
            yield Piece(
                path=path,
                cell=None,
                line=start + 1,
                end_line=end,
                kind=kind,
                name=None,
                text="\n".join(lines[start:end]),
                link=repo.link(path, start + 1, end),
                in_tests=is_test(path),
                **_code(kind, stripped, start + 1, end),
            )
        start = end


# Words

_RUN = re.compile(r"[^\W\d_]+|\d+(?:\.\d+)?")
CAMEL = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+")
_SHORT_PLURAL = re.compile(r"(?<![A-Za-z])([A-Z]{2,})s(?![A-Za-z])")
_DIGIT_GROUP = re.compile(r"(?<=\d)[,_](?=\d{3}(?!\d))")
_NUMBERS = "zero one two three four five six seven eight nine ten eleven twelve"
NUMBER_WORDS = {word: str(value) for value, word in enumerate(_NUMBERS.split())}
_COMMON_TEXT = """
a an and any are as at be been by can do does for from has have in into is it its of on one or so
that the their them then they this to up use used uses using was when which while with
self def return none true false str int
"""
_COMMON = set(_COMMON_TEXT.split())


_ABOUT_TESTS = re.compile(
    r"^(?:unit[- ])?tests\b|\btest (?:cases?|coverage|suites?)\b|\btested with\b"
    r"|\b(?:api|automated|component|end-to-end|e2e|integration|property-based|regression|ui|unit)"
    r"[- ]test(?:s|ed|ing)?\b",
    re.IGNORECASE,
)


def is_about_tests(claim: str) -> bool:
    """Whether a claim is about the tests of a program, so that tests can prove it."""
    return _ABOUT_TESTS.search(claim) is not None


def split_words(text: str) -> Iterator[str]:
    """Words in a comparable form: ``hashPasswords`` gives hashpassword, hash, password."""
    text = _SHORT_PLURAL.sub(r"\1", _DIGIT_GROUP.sub("", text))  # "CVs" is "cv" in code.
    for run in _RUN.findall(text):
        parts = CAMEL.findall(run) if run.isascii() else []
        for part in {run, *parts}:
            word = part.lower()
            if word not in _COMMON:
                yield NUMBER_WORDS.get(word) or (_stem(word) if word.isalpha() else word)


def _stem(word: str) -> str:
    """Drop common English endings, so that "hashes" and "hashing" both find "hash"."""
    for ending in ("ing", "ed", "es", "s"):
        if word.endswith(ending) and len(word) - len(ending) >= 3:
            word = word.removesuffix(ending)
            break
    if word.endswith("y"):
        return word[:-1] + "i"  # "retry" and "retries" both become "retri".
    if len(word) > 3 and word[-1] == word[-2]:
        word = word[:-1]
    return word.removesuffix("e") if len(word) > 3 else word


def _weighted_words(piece: Piece) -> dict[str, float]:
    """A name says more about a piece of code than a word somewhere inside it."""
    words: Counter[str] = Counter()
    for text, weight in (
        (piece.text, 1),
        (piece.path, 1),
        (" ".join(piece.uses), 1),
        (piece.name or "", 4),
    ):
        for word in split_words(text):
            words[word] += weight
    return dict(words)
