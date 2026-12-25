"""Finds where a JavaScript or TypeScript file really uses an imported package.

There is no parser here, only rules that look at the text without comments and strings.
So they accept clear uses only: a call, a JSX tag, a decorator, a base class. Everything
that is less clear is reported as unclear, never as proof.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from .comments import strip_comments
from .files import suffix
from .pysource import Use, UseKind

_NAME = r"[A-Za-z_$][\w$]*"
_PACKAGE = r"""["'`](?P<package>[^"'`\n]+)["'`]"""
_IMPORT = re.compile(
    rf"\bimport\s+(?P<type>type\s+(?!from\b))?(?P<names>[\w$*{{][\w$*\s,{{}}]*?)\s*from\s*{_PACKAGE}"
)
_REQUIRE = re.compile(
    rf"\b(?:const|let|var)\s+(?P<names>{_NAME}|\{{[^{{}}]*\}})\s*(?::[^=\n]+)?="
    rf"\s*\(?\s*(?:await\s+import|require)\s*\(\s*{_PACKAGE}\s*\)(?:\s*\)\s*\.default\b)?"
)
_ANY_LOAD = re.compile(rf"\b(?:from|import|require)\s*\(?\s*{_PACKAGE}")


@dataclass(frozen=True)
class ScriptReport:
    uses: tuple[Use, ...] = ()
    has_unused_import: bool = False
    is_unclear: bool = False
    """The package is loaded, but these rules cannot tell whether it does anything."""


def analyse_script(path: str, text: str, packages: Sequence[str]) -> ScriptReport:
    stripped = strip_comments(path, text)
    code, bare = "\n".join(stripped.lines), "\n".join(stripped.bare)
    loads = [match for match in _ANY_LOAD.finditer(code) if _is_from(match["package"], packages)]
    if any(not bare[match.start()].strip() for match in loads):
        # Inside a text, or our rules lost track of where a text ends.
        return ScriptReport(is_unclear=True)
    if not loads:
        return ScriptReport()

    names: dict[str, str] = {}
    spans: list[tuple[int, int]] = []
    only_types = True
    unclear = False
    for match in (*_IMPORT.finditer(code), *_REQUIRE.finditer(code)):
        if not _is_from(match["package"], packages):
            continue
        spans.append(match.span())
        if match.groupdict().get("type"):
            continue
        for name, original in _names(match["names"]):
            only_types = False
            names[name] = f"{match['package']}.{original}" if original else match["package"]
    # Something like import "package" or export * from "package" binds no name.
    if len(spans) < len(loads):
        only_types = False
        unclear = True

    # Blank the imports themselves, so that they do not count as uses.
    for first, last in spans:
        bare = bare[:first] + re.sub(r"[^\n]", " ", bare[first:last]) + bare[last:]
        code = code[:first] + re.sub(r"[^\n]", " ", code[first:last]) + code[last:]

    uses: list[Use] = []
    unused = False
    is_plain = suffix(path) in {".js", ".jsx", ".mjs", ".cjs"}
    for name, symbol in names.items():
        places = list(re.finditer(rf"(?<![\w$.]){re.escape(name)}(?![\w$])", bare))
        if not places:
            # It may still be used inside a text, as in `${name()}`.
            unused = True
            unclear |= re.search(rf"(?<![\w$.]){re.escape(name)}(?![\w$])", code) is not None
        elif _is_bound_again(name, bare):
            unclear = True
        else:
            found = [
                Use(line, line, kind, symbol)
                for place in places
                if (kind := _kind(place, bare, code, is_plain))
                for line in [bare.count("\n", 0, place.start()) + 1]
            ]
            uses += found
            unclear |= not found
    if only_types:
        return ScriptReport(has_unused_import=True)
    return ScriptReport(tuple(uses), unused, unclear and not uses)


def imported_packages(code: str) -> dict[str, str]:
    """For the search: the real name behind each short name in a file."""
    return {
        name: f"{match['package']}.{original}" if original else match["package"]
        for match in (*_IMPORT.finditer(code), *_REQUIRE.finditer(code))
        if not match["package"].startswith(".")
        for name, original in _names(match["names"])
    }


def _is_from(package: str, packages: Sequence[str]) -> bool:
    return any(package == name or package.startswith(f"{name}/") for name in packages)


def _names(clause: str) -> Iterator[tuple[str, str]]:
    """Pairs of (name in this file, name in the package). The second is empty for the whole."""
    outside, _, inside = clause.partition("{")
    for part in outside.split(","):
        if match := re.fullmatch(rf"\s*(?:\*\s*as\s+)?({_NAME})\s*", part):
            yield match[1], ""
    for part in inside.rstrip("} \n\t").split(","):
        # { a }, { a as b } in an import, and { a: b } or { a = 1 } in a require.
        match = re.match(rf"\s*(?!type\s+{_NAME})({_NAME})(?:\s*(?::|\bas\b)\s*({_NAME}))?", part)
        if match:
            yield match[2] or match[1], match[1]


def _is_bound_again(name: str, bare: str) -> bool:
    """Whether the file uses the same name for something else, such as a parameter."""
    word = rf"(?<![\w$.]){re.escape(name)}(?![\w$])"
    declared = rf"\b(?:const|let|var|function|class|interface|type|enum)\s+{word}"
    unpacked = rf"\b(?:const|let|var)\s*[{{\[][^=;]*?(?<!:\s){word}[^=;]*?[}}\]]\s*="
    arrow = rf"{word}\s*=>|\([^()]*?(?<![:.]\s){word}[^()]*\)\s*(?::[^={{;()]*)?=>"
    parameter = rf"\bfunction\b[^()]*\([^()]*?(?<![:=]\s){word}[^()]*\)"
    return any(re.search(rule, bare) for rule in (declared, unpacked, arrow, parameter))


def _kind(place: re.Match[str], bare: str, code: str, is_plain: bool) -> UseKind | None:
    before, after = bare[: place.start()][-80:], bare[place.end() :][:200]
    if re.search(r"\bclass\b[^{};]*\bextends\s+$", before):
        return UseKind.BASE_CLASS
    if before.endswith("@"):
        return UseKind.DECORATOR
    if re.search(r"(?<![\w$)\]])<$", before) and re.match(r"(?:\.[\w$]+)*(?:[\s/>]|$)", after):
        return UseKind.CALL  # A JSX tag. After a word, "<" would open a type instead.
    if re.match(r"(?:\s*\??\.\s*[\w$]+)*\s*(?:<[^<>()=;]*>)?\s*\(", after):
        return UseKind.CALL
    if code[place.end() : place.end() + 1] == "`":
        return UseKind.CALL
    # Passed on as a value, as in app.use(cors). In TypeScript this could also be a type.
    if is_plain and re.search(r"[(,=\[:]\s*$", before) and re.match(r"\s*[),;\]}\n]", after):
        return UseKind.REFERENCE
    return None
