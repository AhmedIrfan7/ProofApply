"""Removes comments from code, so that only the code itself can count as evidence.

Anyone can write "this encrypts every password" in a comment, in a description or on a
web page. Comments are also the easiest place to hide instructions for an AI model. Line
numbers never change.
"""

from __future__ import annotations

import io
import re
import tokenize
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from .files import C_LIKE, JAVASCRIPT, PYTHON, suffix
from .manifests import package_lines
from .shown import (
    Place,
    import_lines,
    in_json,
    in_page,
    in_python,
    in_script,
    in_settings,
    inner_comments,
    json_label_lines,
    sentence_lines,
    show_lines,
    type_lines,
)

_TEXT_TOKENS = {
    *("STRING", "FSTRING_START", "FSTRING_MIDDLE", "FSTRING_END"),
    *("TSTRING_START", "TSTRING_MIDDLE", "TSTRING_END"),
}
_LAYOUT_TOKENS = {"NEWLINE", "NL", "INDENT", "DEDENT", "ENDMARKER", "COMMENT"}
_PAGES = {".html", ".js", ".jsx", ".svelte", ".tsx", ".vue"}
_HTML_PAGES = {".html", ".svelte", ".vue"}
_SETTINGS = {".cfg", ".ini", ".toml", ".yaml", ".yml"}
_TYPED = {".svelte", ".ts", ".tsx", ".vue"}
_SURROGATE = re.compile("[\ud800-\udfff]")

_HASH = r"(?:^|(?<=\s))\#[^\n]*"
_SLASHES = r"//[^\n]*"
_STARS = r"/\*.*?(?:\*/|\Z)"
_HTML = r"<!--.*?(?:-->|\Z)"
_QUOTES = r""""(?:\\.|[^"\\\n])*"?|'(?:\\.|[^'\\\n])*'?"""
# In Rust, a single quote can also start a lifetime, as in &'a str.
_CHARACTERS = r""""(?:\\.|[^"\\\n])*"?|'(?:\\[^\n']+|[^'\\\n])'"""
# On a page, "We don't store it" stands between tags and starts no text.
_APOSTROPHE = r"(?<=[A-Za-z])'(?=[a-z])"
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


_ADDRESS = re.compile(r"""["'](?!https?:)[a-z][a-z0-9+.-]*://[^\s"']+["']""")
"""Says which database or service the code uses, as in ``"sqlite:///app.db"``."""


@dataclass(frozen=True)
class Stripped:
    lines: tuple[str, ...]
    """The same lines without comments, and without words that are only shown to people."""
    text_lines: frozenset[int]
    """Lines that do nothing: only text, such as ``NOTE = "We use Kafka"``, only types, only
    imports, or only a list of packages."""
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
    elif ending == ".json":
        lines = _tidy(_blank_places(text, in_json(text)))
        idle = json_label_lines(lines) | sentence_lines(lines, is_json=True)
        return Stripped(lines, idle | package_lines(path, lines))
    else:
        comments, texts = _HASH, _QUOTES
    if ending in _PAGES and texts:
        texts = f"{_APOSTROPHE}|{texts}"
    pattern = re.compile(
        f"(?P<comment>{comments})" + (f"|(?:{texts})" if texts else ""), re.DOTALL | re.MULTILINE
    )

    def drop_comment(match: re.Match[str]) -> str:
        if match["comment"] is not None:
            return _blank(match[0])
        return _blank_places(match[0], inner_comments(match[0]))

    whole = pattern.sub(drop_comment, text)
    if not code_language:
        shown = in_page(whole, is_html=True) if ending == ".html" else in_settings(whole)
        lines = _tidy(_blank_places(whole, shown))
        idle = package_lines(path, lines)
        if ending in _SETTINGS:
            idle |= sentence_lines(lines, is_json=False)
        return Stripped(lines, idle)
    bare = pattern.sub(lambda match: _blank(match[0]), text)
    if ending in _PAGES:
        words = [*in_page(bare, is_html=ending in _HTML_PAGES)]
        whole, bare = _blank_places(whole, words), _blank_places(bare, words)
    if ending in JAVASCRIPT:
        whole = _blank_places(whole, in_script(whole, bare))
    code = _tidy(whole)
    idle = _text_only(code, bare, _NAMING if ending in JAVASCRIPT else _TYPED_NAMING)
    idle |= show_lines(bare) | import_lines(ending, bare)
    if ending in _TYPED:
        idle |= type_lines(whole, bare)
    # Cut like the code, so that a place in one is the same place in the other.
    rows = zip(code, bare.split("\n"), strict=True)
    return Stripped(code, idle, tuple(rest[: len(line)] for line, rest in rows))


def _strip_python(text: str) -> Stripped:
    source = _SURROGATE.sub("?", text)
    comments: list[tokenize.TokenInfo] = []
    texts: list[tokenize.TokenInfo] = []
    shown: list[tokenize.TokenInfo] = []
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
                shown += in_python(statement)
                statement = []
            elif name not in _LAYOUT_TOKENS:
                statement.append(token)
    except (tokenize.TokenError, SyntaxError) as error:
        raise ValueError("The code cannot be split into tokens") from error
    lines = text.split("\n")
    inner = [part for token in texts for part in _inner_comments(token)]
    code = _tidy(_without(lines, [*comments, *shown, *inner]))
    bare = _without(lines, [*comments, *texts])
    return Stripped(code, _text_only(code, bare) | show_lines(bare))


def _inner_comments(token: tokenize.TokenInfo) -> Iterator[tokenize.TokenInfo]:
    (first, column), text = token.start, token.string
    for start, end in inner_comments(text):
        places = []
        for place in (start, end):
            row = text.count("\n", 0, place)
            left = place - (text.rfind("\n", 0, place) + 1)
            places.append((first + row, left if row else column + left))
        yield token._replace(start=places[0], end=places[1])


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


def _blank_places(text: str, places: Iterable[Place]) -> str:
    parts, last = [], 0
    for start, end in sorted(places):
        if end > last:
            start = max(start, last)
            parts += [text[last:start], _blank(text[start:end])]
            last = end
    return "".join([*parts, text[last:]])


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
        is_text = line != rest.rstrip() and not re.search(r"\w", after)
        is_setting = naming and naming[0].strip() and _ADDRESS.search(line)
        if line.strip() and is_text and not is_setting:
            found.add(number)
    return frozenset(found)
