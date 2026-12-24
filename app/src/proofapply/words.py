"""Compares texts by their words, so that spaces, case and punctuation do not matter."""

from __future__ import annotations

import re
from itertools import islice

from proofapply_verifier.index import split_words

_SAME = 0.65


def letters(text: str) -> str:
    """Only what carries meaning. It keeps "+" and "#", because C, C++ and C# differ."""
    return re.sub(r"[^\w+#]", "", text.casefold())


def words(text: str) -> tuple[str, ...]:
    return tuple(re.findall(r"\w+", text.casefold()))


_SHORT_FORMS = """ai api aws cli cnn css csv cv db gan gpt gui hr html http id iot ip js json jwt
llm lstm mcp ml nlp ocr os pdf php qa rag rest rl rnn sdk sms sql svm tts ui url ux vr yolo"""
_LETTERS = frozenset(_SHORT_FORMS.split())
_SMALL = frozenset(["a", "an", "and", "for", "from", "in", "of", "on", "or", "the", "to", "with"])


def project_title(project: str) -> str:
    """The name of a repository as people write it: "sara/rag_chat-bot" is "RAG Chat Bot"."""
    parts = re.split(r"[\s_-]+", project.rpartition("/")[2])
    title: list[str] = []
    for part in filter(None, parts):
        if part in _LETTERS:
            part = part.upper()
        elif part.islower() and not (title and part in _SMALL):
            part = part[0].upper() + part[1:]
        title.append(part)
    return " ".join(title) or project


def same_start(one: str, other: str) -> bool:
    """Whether two sentences start with the same three words that carry meaning."""
    first, second = (
        list(islice(filter(None, (set(split_words(word)) for word in words(text))), 3))
        for text in (one, other)
    )
    return len(first) == 3 and first == second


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
