"""Finds words that are only shown to people: page texts, descriptions and notes.

A website that says "7 agents check your paper" proves as little as a README that says so.
Everything here returns places, so that the words can be blanked without moving a line.
When in doubt, words are treated as shown. That can only cost a claim, never prove one.
"""

from __future__ import annotations

import json
import re
import tokenize
from collections.abc import Iterator, Sequence

Place = tuple[int, int]

_MIN_WORDS = 3
"""Shorter texts are mostly names, such as ``title: "Export"``, and help to read the code."""

# Pages. Between ">" of one tag and "<" of the next, or a "{" that starts an expression.
_BETWEEN_TAGS = re.compile(r"(?<![=-])>([^<>{}]*)(?=<[/A-Za-z>!]|\{|\Z)|\}([^<>{}=;()]*)(?=</)")
_CODE_AFTER_TYPE = re.compile(
    r"\s*(?:[(),|&=?\[\].:;+*/]|(?:const|export|extends|function"
    r"|implements|interface|let|return|satisfies|type|var)\b)"
)
_OPERATORS = re.compile(r"&&|\|\||\?\?|=|;|\s\?\s*$")
_ENTITY = re.compile(r"&#?\w+;")
_OWN_LANGUAGE = re.compile(r"<(script|style)\b[^>]*>.*?(?:</\1\s*>|\Z)", re.DOTALL | re.IGNORECASE)

_TEXT = r"""("(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`)"""
_SHOWN_KEY = re.compile(
    r"\b(?:desc|description|heading|headline|label|subtitle|summary|tagline|title|tooltip)"
    rf"\s*[:=]\s*{_TEXT}"
)
_DESCRIPTION = re.compile(r"""^[ \t]*(?:-[ \t]+)?"?description"?[ \t]*[:=][ \t]*(.+)$""", re.M)
_JSON_DESCRIPTION = re.compile(r'"description"\s*:\s*("(?:\\.|[^"\\\n])*")')
_JSON_NOTE = re.compile(r'"(?:content|notes)"\s*:\s*("(?:\\.|[^"\\\n])*")')

# Lines of a type say which data may exist, not that anything makes it.
_TYPE = re.compile(
    r"^[ \t]*(?:export\s+)?(?:declare\s+)?(?:interface\s+\w[^{=;]*\{|type\s+\w[^=;{]*=)", re.M
)
_JSON_LABEL = re.compile(
    r'[\s\[\]{},]*(?:"(?:description|id|index|name|node|notes|title|type)"\s*:\s*'
    r'(?:"(?:\\.|[^"\\\n])*"|\d+)[\s\[\]{},]*)+'
)
_JSON_NAMING = re.compile(r'"(?:description|name|node|notes|title)"\s*:')

# Comments of a program that stands inside a text of another program.
_INNER_COMMENT = re.compile(
    r"^[ \t]*//[^\n]*|(?<=[\s;,(){}])//[ \t][^\n]*|^[ \t]*(?:#+|--)[ \t][^\n]*"
    r"|(?<!\w)/\*.*?\*/|<!--.*?-->",
    re.DOTALL | re.MULTILINE,
)
_JSON_STRING = re.compile(r'"(?:\\.|[^"\\\n])*"')
# The same in JSON, where a line ends with the two characters "\\n".
_JSON_REST = r'(?:\\[^n\n]|[^"\\\n])*'
_JSON_COMMENT = re.compile(
    rf'(?:(?<=")|(?<=\\n))(?:[ ]|\\[rt])*(?://|\#+|--)[ ]{_JSON_REST}'
    rf"|(?<=[ ;,(){{}}])//[ ]{_JSON_REST}"
    r'|(?<!\w)/\*(?:\\.|[^"\\\n])*?\*/'
)

_PYTHON_QUOTES = re.compile(r"""[A-Za-z]*(\"{3}|'{3}|"|')""")
_PYTHON_SHOWS = {"add_heading", "add_paragraph", "caption", "markdown", "subheader"}
_PYTHON_SHOWS_ALONE = {"Paragraph"}
"""Called without anything before it. Paragraph writes into a PDF."""
_PYTHON_TOOLKITS = {"gr", "gradio", "st", "streamlit"}
_TOOLKIT_SHOWS = {
    *("HTML", "Markdown", "caption", "error", "header", "html", "info", "markdown", "subheader"),
    *("success", "text", "title", "toast", "warning", "write"),
}
_PYTHON_DESCRIPTIONS = {"description", "epilog", "help", "summary"}


def in_page(bare: str, *, is_html: bool) -> Iterator[Place]:
    """Words between the tags of HTML or JSX. ``bare`` holds no comments."""
    if is_html:
        bare = _OWN_LANGUAGE.sub(lambda match: re.sub(r"[^\n]", "=", match[0]), bare)
    for match in _BETWEEN_TAGS.finditer(bare):
        group = 1 if match[1] is not None else 2
        words = match[group]
        after_tag = group == 1
        if re.search(r"\w", words) and (is_html or not _looks_like_code(words, after_tag)):
            yield match.span(group)


def _looks_like_code(words: str, after_tag: bool) -> bool:
    """In ``Array<string>, b: Array<`` the signs belong to types, not to tags."""
    plain = _ENTITY.sub("", words)
    return (
        (after_tag and _CODE_AFTER_TYPE.match(plain) is not None)
        or _OPERATORS.search(plain) is not None
        or plain.count("(") != plain.count(")")
    )


def in_script(code: str, bare: str) -> Iterator[Place]:
    """Labels and descriptions in JavaScript objects and attributes."""
    for match in _SHOWN_KEY.finditer(code):
        # The key itself has to be code, not a part of another text.
        if bare[match.start()].isspace():
            continue
        yield from _long_text(match, 1)


def in_settings(code: str) -> Iterator[Place]:
    for match in _DESCRIPTION.finditer(code):
        yield from _long_text(match, 1)


def inner_comments(text: str) -> Iterator[Place]:
    """Comments in code that is kept as a text, such as JavaScript in a Python program."""
    if "\n" in text:
        yield from (match.span() for match in _INNER_COMMENT.finditer(text))


def in_json(text: str) -> Iterator[Place]:
    """Descriptions, comments in scripts, and the notes that people stick next to an n8n
    workflow."""
    for found in _JSON_STRING.finditer(text):
        if "\\n" in found[0]:
            for match in _JSON_COMMENT.finditer(found[0]):
                yield found.start() + match.start(), found.start() + match.end()
    for match in _JSON_DESCRIPTION.finditer(text):
        yield from _long_text(match, 1)
    notes = set(_notes(text))
    for match in _JSON_NOTE.finditer(text):
        try:
            if json.loads(match[1]) in notes:
                yield match.start(1) + 1, match.end(1) - 1
        except ValueError:
            continue


def _notes(text: str) -> Iterator[str]:
    if "stickyNote" not in text and '"notes"' not in text:
        return
    try:
        waiting = [json.loads(text)]
    except (ValueError, RecursionError):
        return
    while waiting:
        item = waiting.pop()
        if isinstance(item, list):
            waiting += item
        elif isinstance(item, dict):
            waiting += item.values()
            values = [item.get("notes")]
            if str(item.get("type", "")).endswith("stickyNote"):
                parameters = item.get("parameters")
                values.append(parameters.get("content") if isinstance(parameters, dict) else None)
            yield from (value for value in values if isinstance(value, str))


def _long_text(match: re.Match[str], group: int) -> Iterator[Place]:
    """The text without its quotes, unless it is only a few words."""
    text = match[group].rstrip().rstrip(",")
    if len(re.findall(r"[^\W\d_]{2,}", text)) >= _MIN_WORDS:
        quoted = len(text) > 1 and text[0] in "\"'`" and text[-1] == text[0]
        yield match.start(group) + quoted, match.start(group) + len(text) - quoted


def in_python(tokens: Sequence[tokenize.TokenInfo]) -> Iterator[tokenize.TokenInfo]:
    """The texts in ``st.markdown("...")`` and ``description="..."``, without their quotes.

    ``tokens`` is one statement without comments and line ends.
    """
    depth = 0
    showing: int | None = None
    for number, token in enumerate(tokens):
        if token.string in ("(", "[", "{"):
            depth += 1
            if token.string == "(" and showing is None and _shows(tokens, number):
                showing = depth
        elif token.string in (")", "]", "}"):
            if showing == depth:
                showing = None
            depth -= 1
        elif depth and (depth == showing or _is_described(tokens, number)):
            if token.type == tokenize.STRING:
                quotes = _PYTHON_QUOTES.match(token.string)
                if quotes and token.string.endswith(quotes[1]):
                    (first, start), (last, end) = token.start, token.end
                    yield token._replace(
                        start=(first, start + len(quotes[0])), end=(last, end - len(quotes[1]))
                    )
            elif tokenize.tok_name[token.type] == "FSTRING_MIDDLE":
                yield token


def _is_described(tokens: Sequence[tokenize.TokenInfo], number: int) -> bool:
    """Whether this text belongs to ``description=("..." "...")``."""
    while number and (tokens[number].type == tokenize.STRING or tokens[number].string == "("):
        number -= 1
    return tokens[number].string == "=" and tokens[number - 1].string in _PYTHON_DESCRIPTIONS


def _shows(tokens: Sequence[tokenize.TokenInfo], number: int) -> bool:
    method = tokens[number - 1].string if number else ""
    if method in _PYTHON_SHOWS_ALONE:
        return True
    if number < 3 or tokens[number - 2].string != ".":
        return False
    if method in _PYTHON_SHOWS:
        return True
    return method in _TOOLKIT_SHOWS and tokens[number - 3].string in _PYTHON_TOOLKITS


# For code without its texts, so that 'import a from "b"' is only 'import a from'.
_IMPORTS = {
    ending: re.compile(rf"^[ \t]*(?:{rule})[ \t]*;?[ \t]*$", re.MULTILINE)
    for endings, rule in (
        (
            ".js .jsx .mjs .cjs .ts .tsx .vue .svelte",
            r"import\b(?!\s*[(.])(?:[\w\s{},*$]*?\bfrom\b)?"
            r"|export\b\s*(?:type\b\s*)?[*{][\w\s{},*$]*?\bfrom\b"
            r"|(?:const|let|var)\s+[\w\s$:{},]+=\s*require\(\s*\)",
        ),
        (".java .kt .kts .scala .swift .dart", r"(?:package|import)\b[\w\s.*{},]*?"),
        (".go", r"package\s+\w+|import\b(?:[ \t]*\w*|\s*\([\w\s.]*?\))"),
        (".cs", r"using\s+(?:static\s+)?[\w.]+(?:\s*=\s*[\w.<>]+)?|namespace\s+[\w.]+"),
        (".c .cc .cpp .cxx .h .hpp", r"#\s*(?:include|pragma)\b[^\n]*|using\s+namespace\s+[\w:]+"),
        (".rs", r"(?:pub(?:\(\w+\))?\s+)?(?:use|mod|extern\s+crate)\s+[\w\s:{},*]+?;"),
        (".php", r"(?:use|namespace)\s+[\w\s\\{},]+?;"),
    )
    for ending in endings.split()
}


def import_lines(ending: str, bare: str) -> frozenset[int]:
    """Lines that only load something, or that name the package of a file."""
    found: set[int] = set()
    if rule := _IMPORTS.get(ending):
        for match in rule.finditer(bare):
            first = bare.count("\n", 0, match.start()) + 1
            found.update(range(first, first + match[0].count("\n") + 1))
    return frozenset(found)


def type_lines(code: str, bare: str) -> frozenset[int]:
    """Lines inside ``interface A { ... }`` and ``type A = ...`` in TypeScript.

    ``bare`` is ``code`` without its texts.
    """
    found: set[int] = set()
    for match in _TYPE.finditer(bare):
        depth = 0
        end = match.end() - match[0].endswith("{")
        while end < len(bare):
            sign = bare[end]
            depth += (sign in "{([") - (sign in "})]")
            if depth <= 0 and (sign in ";}" or (sign == "\n" and _is_complete(code, end))):
                break
            end += 1
        first = bare.count("\n", 0, match.start()) + 1
        found.update(range(first, first + bare.count("\n", match.start(), end) + 1))
    return frozenset(found)


def _is_complete(code: str, end: int) -> bool:
    """Whether a type without a semicolon ends with this line."""
    before, after = code[max(end - 200, 0) : end].rstrip(), code[end : end + 200].lstrip()
    return not before.endswith(("=", "|", "&", ",")) and not after.startswith(("|", "&", "=", "?"))


def json_label_lines(lines: Sequence[str]) -> frozenset[int]:
    """Lines that only give something a name, such as ``"name": "Score Candidate"``."""
    return frozenset(
        number
        for number, line in enumerate(lines, start=1)
        if _JSON_NAMING.search(line) and _JSON_LABEL.fullmatch(line)
    )


_SENTENCE = 5
"""Words. Shorter texts in a settings file are mostly names and commands."""
_CODE_SIGN = re.compile(
    r"[{}$<>=;|`]|&&|--\w|\w\(|^\s*(?:CREATE|DELETE|INSERT|SELECT|UPDATE|WITH)\b"
)
_JSON_TEXTS = re.compile(
    r'[\s\[\]{},]*(?:(?:"(?:\\.|[^"\\])*"\s*:\s*)?(?:"(?:\\.|[^"\\])*"|true|false|null)[\s\[\]{},]*)+'
)
_JSON_TEXT = re.compile(r'"((?:\\.|[^"\\])*)"(\s*:)?')
_SETTING = re.compile(r"""\s*(?:-\s+)?(?:["']?([\w.-]+)["']?\s*[:=]\s*)?(\S.*)""")
_COMMANDS = {"args", "cmd", "command", "entrypoint", "exec", "query", "run", "script", "sql"}


def sentence_lines(lines: Sequence[str], *, is_json: bool) -> frozenset[int]:
    """Lines of data that hold a sentence, such as ``"note": "It encrypts every file twice"``.

    Nobody knows what a program does with it, so it proves as little as ``NOTE = "..."``.
    """
    return frozenset(
        number
        for number, line in enumerate(lines, start=1)
        if (_holds_only_texts(line) if is_json else _sets_a_sentence(line))
    )


def _holds_only_texts(line: str) -> bool:
    if not _JSON_TEXTS.fullmatch(line):
        return False
    # n8n starts a text with "=".
    texts = [text.removeprefix("=") for text, is_key in _JSON_TEXT.findall(line) if not is_key]
    return any(map(_is_sentence, texts)) and not any(map(_CODE_SIGN.search, texts))


def _sets_a_sentence(line: str) -> bool:
    match = _SETTING.fullmatch(line)
    return match is not None and match[1] not in _COMMANDS and _is_sentence(match[2])


def _is_sentence(text: str) -> bool:
    text = re.sub(r"\\[nrt]", " ", text)
    return len(re.findall(r"[^\W\d_]{2,}", text)) >= _SENTENCE and not _CODE_SIGN.search(text)


_ONLY_SHOWS = re.compile(
    rf"\s*(?:\w+\.)*(?:(?:{'|'.join(sorted(_PYTHON_TOOLKITS))})\.(?:sidebar\.)?"
    rf"(?:{'|'.join(sorted(_TOOLKIT_SHOWS))})|\w+\.(?:{'|'.join(sorted(_PYTHON_SHOWS))}))"
    r"\((?:[\s,)]|unsafe_allow_html=True)*"
)


_LEVELS = "critical|debug|error|exception|fatal|info|log|trace|warn|warning"
# A program that prints "Sends 5 emails" has not sent any.
_ONLY_PRINTS = re.compile(
    rf"\s*(?:print|printf|println!?|puts|echo|(?:console|log|logger|logging|_logger)\.(?:{_LEVELS})"
    r"|(?:self|this)\._?(?:log|logger)\.(?:" + _LEVELS + r")"
    r"|System\.out\.print(?:ln|f)?|fmt\.Print(?:ln|f)?)"
    r"\([\s,)]*;?\s*"
)


def show_lines(bare: str) -> frozenset[int]:
    """Lines such as ``st.markdown("...")``, where nothing is left without the text."""
    lines = enumerate(bare.split("\n"), start=1)
    return frozenset(
        number
        for number, line in lines
        if _ONLY_SHOWS.fullmatch(line) or _ONLY_PRINTS.fullmatch(line)
    )
