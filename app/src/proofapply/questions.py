"""Questions that an interviewer may ask about a claim.

Fixed rules choose them, so they cost nothing and contain no facts that could be wrong.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from itertools import cycle

from proofapply_verifier import Role
from proofapply_verifier.technologies import technologies_in

from .ledger import Claim

MOST = 2
# These fit every claim. Each is used once, and then they start again.
_ALWAYS = (
    "How did you test this?",
    "What happens here, step by step?",
    "Why did you build it this way, and what was the other option?",
    "What was the hardest part of this?",
    "What would you change if you built it again?",
    "What breaks first with ten times as many users?",
)
# A narrow topic stands before a wide one, because only the first few are used.
_TOPICS = [
    (re.compile(rf"\b(?:{words})", re.IGNORECASE), question)
    for words, question in (
        (r"retr(?:y|ies)\b|backoff", "What happens after the last attempt fails?"),
        (
            r"authenti|authoriz|jwt|json web token|log(?:s|ged)? in\b|password|permission"
            r"|role-based|sign-?in\b",
            "How could somebody get around this, and what stops them?",
        ),
        (r"cach(?:e|es|ed|ing)\b", "When is a saved answer out of date, and what happens then?"),
        (r"fine-?tun|train(?:s|ing)\b", "How did you measure that the model got better?"),
        (
            r"chunk|embed|knowledge base|rag\b|retriev|semantic|similarity|vector",
            "How do you know that it finds the right passages?",
        ),
        (
            r"classif|detect|predict|ranks\b|ranked\b|ranking\b|scor(?:e|es|ing)\b",
            "How did you check that the results are right?",
        ),
        (
            r"agents?\b|orchestrat|pipeline",
            "What happens when one step gives a wrong or empty answer?",
        ),
        (r"llms?\b|language model|prompt", "What if the model answers in the wrong format?"),
        (
            r"background|queue|schedul(?:e|es|ed|ing)\b",
            "What happens to the work if the program restarts?",
        ),
        (r"limits?\b|at most|maximum", "What does a user see when they reach the limit?"),
        (
            r"csv|documents?\b|docx|files?\b|pars(?:e|es|ing)\b|pdf|upload",
            "What happens with a file that is broken or very large?",
        ),
        (
            r"database|records\b|saves\b|stor(?:e|es|ing)\b",
            "What happens if two people save something at the same time?",
        ),
        (
            r"apis?\b|endpoint|external|fetch|webhook|web search",
            "What happens if the other side is slow or not there?",
        ),
        (
            r"dashboard|displays?\b|interface|pages?\b|shows\b",
            "Who used this, and what did you change after they tried it?",
        ),
    )
]
_NUMBER = re.compile(r"(?<![\w.-])\d[\d,.]*(?<![,.])%?(?![\w-])")


def ask_about(claims: Iterable[Claim]) -> dict[str, list[str]]:
    """One or two questions for each claim, by its id. A question about a topic comes once."""
    asked: set[str] = set()
    always = cycle(_ALWAYS)
    found = {}
    for claim in claims:
        new = [question for question in _questions(claim) if question not in asked][:MOST]
        asked.update(new)
        found[claim.id] = new or [next(always)]
    return found


def _questions(claim: Claim) -> Iterable[str]:
    if claim.role is Role.CONTRIBUTED:
        yield "Which part of this did you write yourself?"
    numbers = list(dict.fromkeys(_NUMBER.findall(claim.text)))
    if len(numbers) == 1:
        yield f"Why {numbers[0]}, and what changes with another number?"
    elif numbers:
        yield f"Why {', '.join(numbers[:-1])} and {numbers[-1]}, and not other numbers?"
    yield from (question for words, question in _TOPICS if words.search(claim.text))
    for name in technologies_in(claim.text)[:1]:
        yield f"Why {name}, and what else did you consider?"
