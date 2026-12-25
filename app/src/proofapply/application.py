"""One application, from draft to export. Nothing is exported before the student approves it."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from pathlib import Path

from proofapply_verifier.index import split_words
from proofapply_verifier.technologies import LANGUAGES
from pydantic import BaseModel, ConfigDict

from .job import Job, Need, known_names
from .ledger import Claim, Skill, cv_name
from .profile import Profile
from .research import Company
from .write import Draft

_BACHELOR = re.compile(r"(?i:\b(bachelor|undergraduate))|\bB\.?Sc?\b")
_HIGHER = re.compile(r"(?i:\b(master'?s|ph\.?d|doctorate)\b)|\bM\.?Sc\b|\bMS (?=in\b|degree\b)")
_DEGREE = re.compile(r"\bdegree\b", re.IGNORECASE)
_DEGREE_WORDS = set(split_words("bachelor bachelors master masters degree bs bsc ms msc in of"))


_MAX_LANGUAGE_WORDS = 6


class NotApprovedError(RuntimeError):
    """The student has not decided about every claim yet."""


class Answer(BaseModel):
    """What shows one need of the job, if anything does."""

    model_config = ConfigDict(frozen=True)

    need: Need
    claims: tuple[str, ...]
    """Ids of claims in the draft."""
    skills: tuple[str, ...]
    """Technologies that fixed rules found in the code."""
    stated: bool
    """Whether it is in the student's own details, such as a degree or a language."""
    partly: bool = False
    """Whether only a part of it is shown."""

    @property
    def is_shown(self) -> bool:
        return bool(self.claims or self.skills or self.stated)


class Application(BaseModel):
    model_config = ConfigDict(frozen=True)

    job: Job
    profile: Profile
    claims: tuple[Claim, ...]
    skills: tuple[Skill, ...]
    draft: Draft
    company: Company = Company()
    links: Mapping[str, str]
    """The web address of each project."""
    periods: Mapping[str, str] = {}
    """When the student committed to each project."""
    left_out: tuple[str, ...] = ()
    """Projects without a commit by the student."""
    approvals: Mapping[str, str] = {}
    """For each approved claim, a fingerprint of exactly what was approved."""
    rejected: tuple[str, ...] = ()
    """Claims that the student does not want in any version."""
    approved_opening: str | None = None
    """The opening as it was approved. None only in applications that were saved before we asked."""
    old_openings: tuple[str, ...] = ()

    def claim(self, name: str) -> Claim:
        return next(claim for claim in self.claims if claim.id == name)

    @property
    def undecided(self) -> tuple[Claim, ...]:
        """Claims in the draft that still need a yes or a no."""
        return tuple(
            claim for claim in map(self.claim, self.draft.claim_ids) if not self._is_approved(claim)
        )

    @property
    def waiting_opening(self) -> str:
        """The sentence that an AI model wrote freely, if the student has not accepted it yet."""
        opening = self.draft.opening
        return "" if self.approved_opening in (None, opening) else opening

    @property
    def usable(self) -> tuple[Claim, ...]:
        """Claims that passed the check and that the student has not turned down."""
        return tuple(
            claim for claim in self.claims if claim.passed and claim.id not in self.rejected
        )

    @property
    def spare(self) -> tuple[Claim, ...]:
        """Usable claims that the draft leaves out. The student may still want them."""
        used = self.draft.claim_ids
        return tuple(claim for claim in self.usable if claim.id not in used)

    @property
    def answers(self) -> tuple[Answer, ...]:
        """What shows each need of the job. Only for the student."""
        claims = [self.claim(name) for name in self.draft.claim_ids]
        technologies = {skill.technology for skill in self.skills}

        def answer(need: Need) -> Answer:
            fitting = [claim for claim in claims if need.id in claim.needs]
            skills = [
                name
                for name in map(cv_name, known_names(list(need.technologies)))
                if name in technologies and (name not in LANGUAGES or _is_short(need))
            ]
            stated = _is_stated(need, self.profile)
            return Answer(
                need=need,
                claims=tuple(claim.id for claim in fitting),
                skills=tuple(skills),
                stated=stated,
                partly=bool(fitting)
                and not (skills or stated)
                and all(need.id in claim.partly for claim in fitting),
            )

        return tuple(answer(need) for need in self.job.needs)

    @property
    def gaps(self) -> tuple[Need, ...]:
        """What the job asks for and this application does not show."""
        return tuple(answer.need for answer in self.answers if not answer.is_shown)

    def approve(self, name: str) -> Application:
        claim = self.claim(name)
        if not claim.passed:
            raise NotApprovedError(f"{name} did not pass the check, so it cannot be used")
        return self._with(
            approvals={**self.approvals, name: fingerprint(claim)},
            rejected=tuple(item for item in self.rejected if item != name),
        )

    def reject(self, name: str) -> Application:
        kept = {key: value for key, value in self.approvals.items() if key != name}
        return self._with(
            approvals=kept,
            rejected=tuple(dict.fromkeys([*self.rejected, name])),
            draft=self.draft.without([name]),
        )

    def add(self, name: str) -> Application:
        """Approve a claim that the draft leaves out, and use it."""
        application = self.approve(name)
        draft = application.draft.plus(self.claim(name).project, name)
        return application._with(draft=draft)

    def approve_opening(self) -> Application:
        return self._with(approved_opening=self.draft.opening)

    def without_opening(self) -> Application:
        """The student does not want the sentence that the AI model wrote."""
        return self._with(
            draft=self.draft.model_copy(update={"opening": ""}),
            old_openings=(*self.old_openings, self.draft.opening),
        )

    def rewritten(self, draft: Draft) -> Application:
        """Another version. What was approved before stays approved, and the rest has to wait."""
        return self._with(
            draft=draft,
            old_openings=(*self.old_openings, self.draft.opening),
            approved_opening=self.approved_opening or "",
        )

    def check_ready(self) -> None:
        """The last gate. Only this code decides, never an AI model."""
        for claim in map(self.claim, self.draft.claim_ids):
            if not claim.passed or not claim.evidence:
                raise NotApprovedError(f"{claim.id} did not pass the check")
        if waiting := self.undecided:
            names = ", ".join(claim.id for claim in waiting)
            raise NotApprovedError(f"Approve or reject these claims first: {names}")
        if self.waiting_opening:
            raise NotApprovedError("Approve or reject the start of the email first")
        known = {skill.technology for skill in self.skills}
        if unknown := set(self.draft.skills) - known:
            raise NotApprovedError(f"Skills without evidence: {', '.join(sorted(unknown))}")

    def _is_approved(self, claim: Claim) -> bool:
        return self.approvals.get(claim.id) == fingerprint(claim)

    def _with(self, **changes: object) -> Application:
        return self.model_copy(update=changes)

    def save(self, path: Path) -> None:
        path.write_text(self.model_dump_json(indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> Application:
        return cls.model_validate_json(path.read_text(encoding="utf-8"))


def _is_short(need: Need) -> bool:
    """Using Python shows "Good knowledge of Python", but not "Train models with Python"."""
    return len(set(split_words(need.summary))) <= _MAX_LANGUAGE_WORDS


def _is_stated(need: Need, profile: Profile) -> bool:
    """Whether the student's own details answer this need, such as a degree or a language."""
    text = f"{need.quote}. {need.summary}"
    if any(
        re.search(rf"(?<!\w){re.escape(skill)}(?!\w)", text, re.IGNORECASE)
        for skill in profile.other_skills
    ):
        return True
    bachelor, higher = _BACHELOR.search(text), _HIGHER.search(text)
    if not (bachelor or higher or _DEGREE.search(text)):
        return False
    titles = [item.title for item in profile.education]
    if higher and not bachelor:
        titles = [title for title in titles if _HIGHER.search(title)]
    fields = {word for title in titles for word in split_words(title)} - _DEGREE_WORDS
    return bool(fields.intersection(split_words(text)))


def fingerprint(claim: Claim) -> str:
    """Changes if the sentence, the evidence or the result changes, so an old yes expires."""
    return hashlib.sha256(claim.model_dump_json().encode()).hexdigest()
