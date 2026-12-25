"""Compares what a setting counts, by its name, with the words of a claim.

"Runs an agent up to 15 times" is wrong if the code says ``max_iterations=15``, because one run
may take 15 steps. Small AI models overlook this every time, but the name gives it away.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

_KINDS = tuple(
    (frozenset(names.split()), re.compile(rf"\b(?:{words})", re.IGNORECASE))
    for names, words in (
        (
            "cycle cycles hop hops iter iteration iterations iters loop loops recursion round"
            " rounds step steps turn turns",
            r"action|call|cycl|decision|hop|iterat|loop|recurs|round|step|tool[- ]call|turn",
        ),
        (
            "cooldown days delay delays expire expires expiry hours interval minutes seconds secs"
            " timeout timeouts ttl",
            r"day|delay|expir|hour|long|minute|month|ms\b|milli|pause|second|time\b|time-?out|week"
            r"|wait|year|\d+ ?(?:h|min|s)\b",
        ),
        # Three attempts are one try and two retries.
        (
            "attempt attempts tries",
            r"attempt|tr(?:ied|ies|y|ying)\b"
            r"|^(?!.*\b(?:repeat|re-?tr)).*\b(?:again|fail|times\b|twice)",
        ),
        ("retries retry", r"again|attempt|fail|repeat|re-?tr|times\b|tr(?:ied|ies|y|ying)\b|twice"),
        ("token tokens", r"context|token|word"),
        ("char characters chars", r"character|letter|long|sign"),
    )
)
_SET = re.compile(r"""([A-Za-z_]\w*)["']?\s*(?::[^=<>:]*)?[:=<>]""")
_STOP = re.compile(r"\b(stop_after_\w+)\(\s*$")
_PART = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])")


def counts_something_else(claim: str, before: Iterable[str]) -> bool:
    """Whether the claim never speaks of what the number counts.

    ``before`` holds the text in front of the number, for each quoted line that contains it.
    A name we do not know settles nothing, and neither does another line with such a name.
    """
    kinds = [_kind(text) for text in before]
    return bool(kinds) and all(kind is not None and not kind.search(claim) for kind in kinds)


def _kind(before: str) -> re.Pattern[str] | None:
    # In "run(steps=4, k=2)", the steps have nothing to do with the 2.
    names = _STOP.findall(before) or _SET.findall(re.split(r"[,;{(]", before)[-1])
    if not names:
        return None
    parts = {part.lower() for part in _PART.findall(names[-1])}
    return next((words for known, words in _KINDS if parts & known), None)
