"""One application, from draft to export. Nothing is exported before the student approves it."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from pathlib import Path

from proofapply_verifier.index import split_words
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


class NotApprovedError(RuntimeError):
    """The student has not decided about every claim yet."""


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
    left_out: tuple[str, ...] = ()
    """Projects without a commit by the student."""
    approvals: Mapping[str, str] = {}
    """For each approved claim, a fingerprint of exactly what was approved."""

    def claim(self, name: str) -> Claim:
        return next(claim for claim in self.claims if claim.id == name)

    @property
    def undecided(self) -> tuple[Claim, ...]:
        """Claims in the draft that still need a yes or a no."""
        return tuple(
            claim for claim in map(self.claim, self.draft.claim_ids) if not self._is_approved(claim)
        )

    @property
    def gaps(self) -> tuple[Need, ...]:
        """What the job asks for and this application does not show. Only for the student."""
        answered = {need for name in self.draft.claim_ids for need in self.claim(name).needs}
        skills = {skill.technology for skill in self.skills}
        return tuple(
            need
            for need in self.job.needs
            if need.id not in answered
            and not _is_stated(need, self.profile)
            and not skills.intersection(map(cv_name, known_names(list(need.technologies))))
        )

    def approve(self, name: str) -> Application:
        claim = self.claim(name)
        if not claim.passed:
            raise NotApprovedError(f"{name} did not pass the check, so it cannot be used")
        return self._with(approvals={**self.approvals, name: fingerprint(claim)})

    def reject(self, name: str) -> Application:
        kept = {key: value for key, value in self.approvals.items() if key != name}
        return self._with(approvals=kept, draft=self.draft.without([name]))

    def without_opening(self) -> Application:
        """The student does not want the sentence that the AI model wrote."""
        return self._with(draft=self.draft.model_copy(update={"opening": ""}))

    def check_ready(self) -> None:
        """The last gate. Only this code decides, never an AI model."""
        for claim in map(self.claim, self.draft.claim_ids):
            if not claim.passed or not claim.evidence:
                raise NotApprovedError(f"{claim.id} did not pass the check")
        if waiting := self.undecided:
            names = ", ".join(claim.id for claim in waiting)
            raise NotApprovedError(f"Approve or reject these claims first: {names}")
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
