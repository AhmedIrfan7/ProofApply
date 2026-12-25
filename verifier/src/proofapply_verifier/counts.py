"""Counts things that code writes one after the other.

Nothing in the code says "six" when a list holds six names. So a claim such as "Offers six
sizes" can only be checked by counting: the members of a list, or lines of the same kind,
such as six calls of ``add_node``.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterator, Sequence

_TEXT = r"""(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`)"""
_KINDS = tuple(
    (kind, re.compile(pattern))
    for kind, pattern in (
        ("call", r"((?:await )?[\w.]+\()"),
        ("tag", r"(<\w[\w.-]*)[\s>]"),
        ("dash", r"(- )\S"),
        ("constant", r"()[A-Z][A-Z0-9_]*\s*=\s*\S"),
        ("entry", rf"()(?:{_TEXT}|\w+)\s*:\s*\S"),
        ("item", rf"()(?:{_TEXT}|[\w.]+),?\s*$"),
    )
)
_CLOSING = re.compile(r"[)\]}]+[,;]?\s*$|</\w[\w.-]*>\s*$")
_FEWEST_QUOTED = 2


def counts(rows: Sequence[str], quoted: Collection[int]) -> set[int]:
    """How many members each list has that the quoted rows belong to.

    ``quoted`` are places in ``rows``. All members count, not only the quoted ones, because a
    claim of six is wrong if there is a seventh.
    """
    found = {size for place in quoted for size in _in_one_row(rows[place])}
    for run in _runs(rows):
        if len(run.intersection(quoted)) >= _FEWEST_QUOTED:
            found.add(len(run))
    return found


def _runs(rows: Sequence[str]) -> Iterator[set[int]]:
    """Rows of the same kind and depth. What is deeper belongs to the row above it."""
    open_runs: dict[int, tuple[tuple[str, str], set[int]]] = {}
    for place, row in enumerate(rows):
        text = row.strip()
        if not text:
            continue
        depth = len(row) - len(row.lstrip())
        for deeper in [other for other in open_runs if other > depth]:
            yield open_runs.pop(deeper)[1]
        if _CLOSING.match(text):
            continue
        kind = _kind(text)
        before = open_runs.get(depth)
        if kind and before and before[0] == kind:
            before[1].add(place)
            continue
        if before:
            yield open_runs.pop(depth)[1]
        if kind:
            open_runs[depth] = (kind, {place})
    for _, run in open_runs.values():
        yield run


def _kind(text: str) -> tuple[str, str] | None:
    for kind, pattern in _KINDS:
        if match := pattern.match(text):
            return kind, match[1]
    return None


def _in_one_row(row: str) -> Iterator[int]:
    """The sizes of lists such as ``["a", "b"]``. The arguments of a call are not a list."""
    text = re.sub(_TEXT, "x", row)
    for match in re.finditer(r"(?<![\w\])])[\[({]([^\[\](){}]*)[\])}]|Literal\[([^\[\]]*)\]", text):
        members = [part for part in (match[1] or match[2] or "").split(",") if part.strip()]
        if len(members) > 1:
            yield len(members)
