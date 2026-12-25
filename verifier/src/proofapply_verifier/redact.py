"""Hides passwords and keys before any code is shown to an AI model or written to a log.

This is a safety net for secrets that were committed by mistake. It hides too much
rather than too little, and it cannot find every secret.
"""

from __future__ import annotations

import math
import re
from collections import Counter

HIDDEN = "[hidden]"

_PRIVATE_KEY = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----.*?"
    r"(?:-----END [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----|\Z)",
    re.DOTALL,
)
_KNOWN = re.compile(
    r"""(?<![A-Za-z0-9])(?:
        (?:sk|pk|rk)[-_][A-Za-z0-9_-]{16,}
        | gh[opsur]_[A-Za-z0-9]{20,} | github_pat_\w{20,} | glpat-[\w-]{16,}
        | (?:AKIA|ASIA)[A-Z0-9]{16} | AIza[\w-]{30,} | ya29\.[\w-]{20,}
        | xox[a-z]-[\w-]{10,} | xapp-[\w-]{10,}
        | (?:hf|gsk|npm|lsv2|dop_v1|shpat|whsec|r8)_\w{16,} | (?:tvly|pypi|key)-[\w-]{16,}
        | SG\.[\w-]{16,}\.[\w-]{16,}
        | eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]*
    )""",
    re.VERBOSE,
)
_ADDRESS = re.compile(r"(?<=://)[^\s/@\"'`{}$<>]*:[^\s/@\"'`{}$<>]+(?=@)")
_SENSITIVE = (
    r"[\w.-]{0,40}(?:passw(?:or)?d|passphrase|secret|api[_-]?key|access[_-]?key|private[_-]?key"
    r"|signing[_-]?key|encryption[_-]?key|credentials?)[\w-]{0,40}"
)
_VALUE = r"(?P<quote>[\"'`])(?P<value>[^\"'`\s]{4,})(?P=quote)"
_NAMED = re.compile(
    rf"(?P<name>{_SENSITIVE}[\"']?\]?\s*(?::\s*[\w\[\]| ]{{1,40}})?[=:]\s*[bfru]?){_VALUE}(?!\s*:)",
    re.IGNORECASE,
)
# A fallback in the code: os.getenv("API_KEY", "...").
_FALLBACK = re.compile(
    rf"(?P<name>\b\w{{0,20}}(?:get|env|default|config)\(\s*[\"']{_SENSITIVE}[\"']\s*,\s*){_VALUE}",
    re.IGNORECASE,
)
_UNQUOTED = re.compile(
    rf"^(?P<name>[ \t]*(?:-[ \t]+|ENV[ \t]+|ARG[ \t]+|export[ \t]+)?{_SENSITIVE}[ \t]*[:=][ \t]*)"
    r"(?!(?:true|false|null|none)[ \t]*$|[A-Za-z_]+(?:\.[A-Za-z_]+)+[ \t]*$)"
    r"(?P<value>[^\s\"'$<{(\[|>&*][^\s\"']{3,})[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)
_QUOTED = re.compile(r"(?P<quote>[\"'`])(?P<value>[A-Za-z0-9+/_=.-]{24,})(?P=quote)")


def redact(text: str, *, settings: bool = False) -> str:
    """The same lines with secrets hidden. ``settings`` also hides ``PASSWORD=x``."""
    text = _PRIVATE_KEY.sub(lambda match: HIDDEN + "\n" * match[0].count("\n"), text)
    text = _KNOWN.sub(HIDDEN, text)
    text = _ADDRESS.sub(HIDDEN, text)
    for pattern in (_NAMED, _FALLBACK):
        text = pattern.sub(_hide_named, text)
    if settings:
        text = _UNQUOTED.sub(rf"\g<name>{HIDDEN}", text)
    return _QUOTED.sub(_hide_random, text)


def _hide_named(match: re.Match[str]) -> str:
    """Hide the value, unless it only repeats the name, as in ``API_KEY = "api_key"``."""
    name = re.search(rf"[\w-]*{_SENSITIVE}", match["name"], re.IGNORECASE)
    if name and _letters(name[0].rpartition(".")[2]) == _letters(match["value"]):
        return match[0]
    return f"{match['name']}{match['quote']}{HIDDEN}{match['quote']}"


def _letters(text: str) -> str:
    return re.sub(r"[\W_]", "", text).lower()


def _hide_random(match: re.Match[str]) -> str:
    """Hide long texts that look random, whatever they are called."""
    value = match["value"]
    counts = Counter(value)
    entropy = -sum(n / len(value) * math.log2(n / len(value)) for n in counts.values())
    has_digit = any(character.isdigit() for character in value)
    has_letter = any(character.isalpha() for character in value)
    words = re.split(r"[/_.=-]", value)
    looks_random = max(map(len, words)) >= 16 and has_digit and has_letter and entropy > 3.2
    return f"{match['quote']}{HIDDEN}{match['quote']}" if looks_random else match[0]
