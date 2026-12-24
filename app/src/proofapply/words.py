"""Compares texts by their words, so that spaces, case and punctuation do not matter."""

from __future__ import annotations

import re

from proofapply_verifier.index import split_words

_SAME = 0.65


def letters(text: str) -> str:
    """Only what carries meaning. It keeps "+" and "#", because C, C++ and C# differ."""
    return re.sub(r"[^\w+#]", "", text.casefold())


def words(text: str) -> tuple[str, ...]:
    return tuple(re.findall(r"\w+", text.casefold()))


def alike(one: str, other: str, share: float | None = None) -> bool:
    """Whether two sentences share so many words that they say the same thing.

    ``share`` is how many of the words have to be the same. Common words do not count, and
    neither do endings: "retrieves" is the same as "retrieved".
    """
    first, second = set(split_words(one)), set(split_words(other))
    numbers = [{word for word in found if word.isdigit()} for found in (first, second)]
    if all(numbers) and numbers[0].isdisjoint(numbers[1]):
        return False
    smaller = min(len(first), len(second))
    return smaller > 0 and len(first & second) >= (share or _SAME) * smaller
