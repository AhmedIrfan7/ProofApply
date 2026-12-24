"""Finds lists of packages. They say what was installed, not that anything uses it.

When in doubt, a line counts as part of a list. That can only cost a claim, never prove one.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from pathlib import PurePosixPath

from .files import suffix

_JSON_LIST = re.compile(r'"(?:\w*dependencies|engines|overrides|resolutions)"\s*:', re.IGNORECASE)
_SECTION = re.compile(r"\s*\[+([^\[\]]+)\]+\s*$")
_PACKAGE_SECTION = re.compile(r"dependenc|packages|extras_require|build-system", re.IGNORECASE)
_ARRAY = re.compile(r"\s*[\w-]*dependencies\s*=\s*\[", re.IGNORECASE)
_REQUIRES = re.compile(r"\s*(?:install|setup|tests)_requires\s*=")
_YAML_LIST = re.compile(r"(?:dev_)?dependencies\s*:", re.IGNORECASE)


def package_lines(path: str, lines: Sequence[str]) -> frozenset[int]:
    """The numbers of the lines that only list packages, counted from 1."""
    name = PurePosixPath(path).name.lower()
    if name.startswith("requirements") and suffix(path) == ".txt":
        return frozenset(range(1, len(lines) + 1))
    if name == "package.json":
        found = _in_json(lines)
    elif suffix(path) == ".toml" or name in {"pipfile", "setup.cfg"}:
        found = _in_sections(lines)
    elif suffix(path) in {".yaml", ".yml"}:
        found = _in_yaml(lines)
    else:
        return frozenset()
    return frozenset(found)


def _in_json(lines: Sequence[str]) -> Iterator[int]:
    inside = False
    for number, line in enumerate(lines, start=1):
        inside = inside or _JSON_LIST.search(line) is not None
        if inside:
            yield number
            inside = "}" not in line


def _in_sections(lines: Sequence[str]) -> Iterator[int]:
    in_section = in_array = in_requires = False
    for number, line in enumerate(lines, start=1):
        if section := _SECTION.match(line):
            in_section = _PACKAGE_SECTION.search(section[1]) is not None
            in_array = in_requires = False
        in_array = in_array or _ARRAY.match(line) is not None
        in_requires = _REQUIRES.match(line) is not None or (in_requires and line[:1].isspace())
        if in_section or in_array or in_requires:
            yield number
        # An extra such as "uvicorn[standard]" does not end the list.
        in_array = in_array and not re.sub(r"\[[\w,\s-]*\]", "", line).rstrip(" ,").endswith("]")


def _in_yaml(lines: Sequence[str]) -> Iterator[int]:
    inside = False
    for number, line in enumerate(lines, start=1):
        if line.strip():
            inside = _YAML_LIST.match(line) is not None or (inside and line[:1] in {" ", "\t", "-"})
        if inside:
            yield number
