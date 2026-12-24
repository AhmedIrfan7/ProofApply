"""What the student says about themselves. We cannot check it, so it is always labelled."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

from proofapply_verifier import Candidate
from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


def _https(url: str) -> str:
    if urlsplit(url).scheme != "https" or not urlsplit(url).hostname:
        raise ValueError("Links must start with https://")
    return url


Link = Annotated[Text, AfterValidator(_https)]


class _Part(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Entry(_Part):
    """A degree, a job or anything else with a place and a time."""

    title: Text
    place: Text
    dates: Text
    details: tuple[Text, ...] = ()


class Profile(_Part):
    name: Text
    email: Text
    phone: Text | None = None
    location: Text | None = None
    links: tuple[Link, ...] = ()
    education: tuple[Entry, ...] = ()
    experience: tuple[Entry, ...] = ()
    other_skills: tuple[Text, ...] = ()
    """Skills that are not in the code, such as spoken languages."""

    commit_emails: tuple[Text, ...] = ()
    github_login: Text | None = None
    """Together these say which commits are the student's. They never appear in the CV."""

    @property
    def candidate(self) -> Candidate:
        return Candidate(frozenset(self.commit_emails), self.github_login)


def load_profile(path: Path) -> Profile:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    profile = Profile.model_validate(data)
    _ = profile.candidate  # Fails early if there is no way to find the student's commits.
    return profile
