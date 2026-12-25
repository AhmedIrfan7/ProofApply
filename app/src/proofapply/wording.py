"""Rules for how a claim is written. They run before the check, so they cost nothing."""

from __future__ import annotations

import re

from proofapply_verifier.technologies import technologies_in

from .ledger import Project

_GUESS = re.compile(
    r"\b(apparent\w*|appear\w*|efficient\w*|likely|possibl\w*|"
    r"potential\w*|probabl\w*|robust\w*|scalable|seamless\w*|seem\w*|suggest\w*)\b",
    re.IGNORECASE,
)
_PRAISE = r"enhanc|ensur|facilitat|guarantee|improv|maximi[sz]|optimi[sz]|streamlin"
_VIRTUES = (
    "accuracy|control|efficiency|flexibility|maintainability|observability|performance|quality|"
    "reasoning|reliability|resilience|robustness|safety|scalability|stability|transparency|usability"
)
# Code shows what happens, never how well it works. So this part of a sentence cannot be true
# or false: "... to ensure reliability", ", improving accuracy", "for detailed observability".
_WHY = re.compile(
    rf",?\s+(?:(?:in order )?to|and|thereby|thus)\s+(?:{_PRAISE})\w*\s.*"
    rf"|,\s*(?:thereby |thus )?(?:{_PRAISE}|enabl)\w*\s.*"
    rf"|,?\s+for\s+(?:[\w-]+\s+){{0,3}}(?:{_VIRTUES})",
    re.IGNORECASE,
)
_PRAISING = (
    r"(?:advanced|complex|comprehensive|cutting-edge|efficient(?:ly)?|intelligent(?:ly)?|powerful"
    r"|robust(?:ly)?|scalable|seamless(?:ly)?|sophisticated|state-of-the-art)"
)
# In "fast and scalable APIs", more than one word would have to go.
_ADJECTIVES = re.compile(
    rf"(?<!\band )(?<!, )(?:\b(an?) )?\b(?:{_PRAISING}(?:,| and)? )+(?=(\w))(?!and\b|numbers?\b)",
    re.IGNORECASE,
)
_JUDGES = re.compile(r"(?:Assess|Check|Compar|Evaluat|Measur|Monitor|Optimi[sz]|Rat|Scor|Test)\w*")
_MIN_LEFT = 5


def without_reasons(claim: str) -> str:
    """The claim without an ending that only says why something is good.

    A shorter claim says less, so this never makes a true claim false.
    """
    for match in _WHY.finditer(claim.rstrip(".")):
        left = claim[: match.start()]
        if match.end() == len(claim.rstrip(".")) and len(left.split()) >= _MIN_LEFT:
            about_quality = " for " in f"{match[0]} " and _JUDGES.match(claim)
            return claim if about_quality else f"{left}."
    return claim


def without_praise(claim: str) -> str:
    """The claim without words such as "advanced". Nobody can show them in code."""

    def rest(match: re.Match[str]) -> str:
        article, following = match[1], match[2]
        if not article:
            return ""
        return f"{'an' if following.lower() in 'aeio' else 'a'} "

    left = _ADJECTIVES.sub(rest, claim)
    return left[:1].upper() + left[1:]


def problem(claim: str, project: Project) -> str | None:
    """Why a recruiter could not read this claim."""
    if not re.match(r"[A-Z][a-z]+s\b", claim):
        return 'start with a verb that ends in "s", such as "Stores"'
    if guess := _GUESS.search(claim):
        return f'say only what the code does, without "{guess[0]}"'
    own = {part for piece in project.index.pieces for part in (piece.name or "").split(".")}
    known = " ".join(technologies_in(claim)).casefold()
    for word in re.findall(r"\w+", claim)[1:]:
        inside = "_" in word or (word in own and not word.islower())
        if inside and word.casefold() not in known:
            return f"{word} is a name inside the code. Say what it does for the user"
    return None
