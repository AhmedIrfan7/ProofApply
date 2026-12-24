"""Removes comments from code, so that only the code itself can count as evidence.

Anyone can write "this encrypts every password" in a comment. Comments are also the
easiest place to hide instructions for an AI model. Line numbers never change.
"""

from __future__ import annotations

import io
import re
import tokenize
from dataclasses import dataclass
from pathlib import PurePosixPath

from .files import C_LIKE, JAVASCRIPT, PYTHON, suffix

_TEXT_TOKENS = {
    *("STRING", "FSTRING_START", "FSTRING_MIDDLE", "FSTRING_END"),
    *("TSTRING_START", "TSTRING_MIDDLE", "TSTRING_END"),
}
_LAYOUT_TOKENS = {"NEWLINE", "NL", "INDENT", "DEDENT", "ENDMARKER", "COMMENT"}
_SURROGATE = re.compile("[\ud800-\udfff]")

_HASH = r"(?:^|(?<=\s))\#[^\n]*"
_SLASHES = r"//[^\n]*"
_STARS = r"/\*.*?(?:\*/|\Z)"
_HTML = r"<!--.*?(?:-->|\Z)"
_QUOTES = r""""(?:\\.|[^"\\\n])*"?|'(?:\\.|[^'\\\n])*'?"""
# In Rust, a single quote can also start a lifetime, as in &'a str.
_CHARACTERS = r""""(?:\\.|[^"\\\n])*"?|'(?:\\[^\n']+|[^'\\\n])'"""
_BACKTICKS = r"`(?:\\.|[^`\\])*(?:`|\Z)"

# What may come before a text without making it do anything: x = "...", return "...".
_NAMING = re.compile(
    r"\s*(?:(?:export|const|let|var|static|readonly|return|yield|default)\s+)*"
    r"(?:[\w.\[\]]+\s*(?::[^=\n]*)?=(?![=>])|\w+\s*:)?"
)
# The same where the type comes first: private static final String NOTE = "...".
_TYPED_NAMING = re.compile(
    r"\s*(?:return\b|(?:[\w.<>\[\]*&?,]+\s+)*[\w.\[\]*&]+\s*(?::[^=\n]*)?=(?![=>]))?"
)


@dataclass(frozen=True)
class Stripped:
    lines: tuple[str, ...]
    """The same lines without comments."""
    text_lines: frozenset[int]
    """Lines that hold nothing but text, such as ``NOTE = "We use Kafka"``."""
    bare: tuple[str, ...] = ()
    """The code without its texts either. Only for languages that we split by braces."""


def strip_comments(path: str, text: str) -> Stripped:
    ending = suffix(path)
    if ending in PYTHON or ending == ".ipynb":
        return _strip_python(text)
    code_language = ending in JAVASCRIPT | C_LIKE
    if ending in {".vue", ".svelte"}:
        comments, texts = f"{_HTML}|{_SLASHES}|{_STARS}", f"{_BACKTICKS}|{_QUOTES}"
    elif ending == ".php":
        comments, texts = rf"{_SLASHES}|{_STARS}|\#(?!\[)[^\n]*", _QUOTES
    elif ending in JAVASCRIPT or ending in {".dart", ".go"}:
        comments, texts = f"{_SLASHES}|{_STARS}", f"{_BACKTICKS}|{_QUOTES}"
    elif code_language:
        comments, texts = f"{_SLASHES}|{_STARS}", _CHARACTERS
    elif ending == ".asm":
        comments, texts = r";[^\n]*", _QUOTES
    elif ending == ".html":
        comments, texts = _HTML, None
    elif ending == ".sql":
        comments, texts = rf"--[^\n]*|{_STARS}", _QUOTES
    elif ending == ".tf":
        comments, texts = f"{_HASH}|{_SLASHES}|{_STARS}", _QUOTES
    elif ending == ".json" or PurePosixPath(path).name.lower() == "package.json":
        return Stripped(tuple(text.split("\n")), frozenset())
    else:
        comments, texts = _HASH, _QUOTES
    pattern = re.compile(
        f"(?P<comment>{comments})" + (f"|(?:{texts})" if texts else ""), re.DOTALL | re.MULTILINE
    )

    def drop_comment(match: re.Match[str]) -> str:
        return _blank(match[0]) if match["comment"] is not None else match[0]

    code = _tidy(pattern.sub(drop_comment, text))
    if not code_language:
        return Stripped(code, frozenset())
    bare = pattern.sub(lambda match: _blank(match[0]), text)
    naming = _NAMING if ending in JAVASCRIPT else _TYPED_NAMING
    # Cut like the code, so that a place in one is the same place in the other.
    rows = zip(code, bare.split("\n"), strict=True)
    return Stripped(
        code, _text_only(code, bare, naming), tuple(rest[: len(line)] for line, rest in rows)
    )


def _strip_python(text: str) -> Stripped:
    source = _SURROGATE.sub("?", text)
    comments: list[tokenize.TokenInfo] = []
    texts: list[tokenize.TokenInfo] = []
    statement: list[tokenize.TokenInfo] = []
    try:
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            name = tokenize.tok_name[token.type]
            if name == "COMMENT":
                comments.append(token)
            elif name in _TEXT_TOKENS:
                texts.append(token)
            if name in {"NEWLINE", "ENDMARKER"}:
                # A text on its own does nothing. It is a docstring or a note.
                if all(tokenize.tok_name[part.type] in _TEXT_TOKENS for part in statement):
                    comments += statement
                statement = []
            elif name not in _LAYOUT_TOKENS:
                statement.append(token)
    except (tokenize.TokenError, SyntaxError) as error:
        raise ValueError("The code cannot be split into tokens") from error
    lines = text.split("\n")
    code = _tidy(_without(lines, comments))
    return Stripped(code, _text_only(code, _without(lines, [*comments, *texts])))


def _without(lines: list[str], tokens: list[tokenize.TokenInfo]) -> str:
    rows = [list(line) for line in lines]
    for token in tokens:
        (first, start), (last, end) = token.start, token.end
        for number in range(first, min(last, len(rows)) + 1):
            row = rows[number - 1]
            left = start if number == first else 0
            right = min(end, len(row)) if number == last else len(row)
            row[left:right] = " " * max(right - left, 0)
    return "\n".join("".join(row) for row in rows)


def _blank(text: str) -> str:
    return re.sub(r"[^\n]", " ", text)


def _tidy(code: str) -> tuple[str, ...]:
    return tuple(line.rstrip() for line in code.split("\n"))


def _text_only(
    code: tuple[str, ...], bare: str, names: re.Pattern[str] = _NAMING
) -> frozenset[int]:
    """Lines with text where nothing but a name is left once the text is taken out."""
    found = set()
    for number, (line, rest) in enumerate(zip(code, bare.split("\n"), strict=True), start=1):
        naming = names.match(rest)
        after = rest[naming.end() :] if naming else rest
        if line.strip() and line != rest.rstrip() and not re.search(r"\w", after):
            found.add(number)
    return frozenset(found)
