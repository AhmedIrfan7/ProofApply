"""Compares texts by their words, so that spaces, case and punctuation do not matter."""

from __future__ import annotations

import re


def letters(text: str) -> str:
    """Only what carries meaning. It keeps "+" and "#", because C, C++ and C# differ."""
    return re.sub(r"[^\w+#]", "", text.casefold())


def words(text: str) -> tuple[str, ...]:
    return tuple(re.findall(r"\w+", text.casefold()))


def alike(one: str, other: str, share: float = 0.5) -> bool:
    """Whether two sentences use so many of the same words that they say the same thing."""
    first, second = set(words(one)), set(words(other))
    return len(first & second) >= share * len(first | second)
