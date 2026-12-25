"""Rules for how a claim is written. They run before the check, so they cost nothing."""

from __future__ import annotations

import re

from proofapply_verifier.index import split_words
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
_WORRIES = r"bias|costs?|errors?|failures?|hallucinations?|latency|mistakes?|overhead"
# Code shows what happens, never how well it works. So this part of a sentence cannot be true
# or false: "... to ensure reliability", ", improving accuracy", "for detailed observability".
_WHY = re.compile(
    rf",?\s+(?:(?:in order )?to|and|thereby|thus)\s+(?:{_PRAISE})\w*\s.*"
    rf"|,\s*(?:thereby |thus )?(?:{_PRAISE}|enabl)\w*\s.*"
    rf"|,?\s+(?:for|to\s+maintain)\s+(?:[\w-]+\s+){{0,3}}(?:{_VIRTUES})"
    rf"|(?:,\s*(?:thereby |thus )?|,?\s+(?:in order )?to\s+)(?:avoid|eliminat|prevent|reduc)\w*\s+"
    rf"(?:[\w-]+\s+){{0,3}}(?:{_WORRIES})",
    re.IGNORECASE,
)
_PRAISING = (
    r"(?:advanced|complex|comprehensive|cutting-edge|efficient(?:ly)?|intelligent(?:ly)?|persistent"
    r"|powerful|robust(?:ly)?|scalable|seamless(?:ly)?|sophisticated|state-of-the-art"
    r"|(?:visually )?(?:appealing|attractive|beautiful|stunning))"
)
# In "fast and scalable APIs", more than one word would have to go.
_ADJECTIVES = re.compile(
    rf"(?<!\band )(?<!, )(?:\b(an?) )?\b(?:{_PRAISING}(?:,| and)? )+(?=(\w))(?!and\b|numbers?\b)",
    re.IGNORECASE,
)
_IN_ANY_PROJECT = frozenset(
    split_words(
        """a accept access across all an and any app application architecture are as at backend
        base based be before between both build by class code common complete component
        configuration configure construct contain control core create custom data dedicated
        define design different during dynamic dynamically each enable entire environment
        establish every execute existing feature file flow for framework from frontend function
        functionality general handle implement implementation in include incoming information
        initialize input integrate integration interact interface internal into is item its
        javascript library logic main maintain manage management mechanism method model module
        multiple necessary new object of offer on operation option or orchestrate organize other
        output parameter perform platform process program project proper provide python relevant
        request resource response result routine run script separate service set setting
        settings setup several single software solution source specific specified standard
        standardized store string structure support system task technology that the their them
        this through to tool type typescript underlying unified up use user utility utilize
        value variable various via way web when while with within without work workflow"""
    )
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
    if _fits_any_project(claim):
        return "this fits any project. Say what exactly this one does, and with what"
    own = {part for piece in project.index.pieces for part in (piece.name or "").split(".")}
    known = " ".join(technologies_in(claim)).casefold()
    for word in re.findall(r"\w+", claim)[1:]:
        inside = "_" in word or (word in own and not word.islower())
        if inside and word.casefold() not in known:
            return f"{word} is a name inside the code. Say what it does for the user"
    return None


def _fits_any_project(claim: str) -> bool:
    """Whether a claim says nothing special, such as "Manages data using components"."""
    if technologies_in(claim) or re.search(r"\d", claim):
        return False
    return len(set(split_words(claim)) - _IN_ANY_PROJECT) < 2
