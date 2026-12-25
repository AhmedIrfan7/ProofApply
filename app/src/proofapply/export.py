"""Turns an approved application into a CV, an evidence report and texts to copy."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from importlib import resources
from typing import Any

import typst
from proofapply_verifier.technologies import LANGUAGES

from .application import Application
from .ledger import Claim, passages
from .words import project_title
from .write import wrote_all

LINKEDIN_LIMIT = 300
"""The most characters LinkedIn allows in the note of an invitation."""
_MAX_TECHNOLOGIES = 7
_LETTER_SIZES = (10.5, 10, 9.5)
"""In points. Smaller ones are hard to read on paper."""


def export(application: Application) -> dict[str, bytes]:
    """Every file by name. Fails if one claim is not approved."""
    application.check_ready()
    return {
        "cv.pdf": _one_page("cv.typ", _cv(application)),
        "evidence.pdf": _pdf("evidence.typ", _evidence(application)),
        "email.txt": email(application).encode(),
        "linkedin.txt": linkedin(application).encode(),
    }


def _pdf(template: str, data: dict[str, Any]) -> bytes:
    """The data goes in as plain values, so text in it can never act as layout code."""
    return typst.compile(_source(template), format="pdf", sys_inputs={"data": json.dumps(data)})


def _one_page(template: str, data: dict[str, Any]) -> bytes:
    """With smaller letters if that is enough. Otherwise two pages in the usual size."""
    for size in _LETTER_SIZES:
        inputs = {"data": json.dumps(data | {"size": size})}
        pages = typst.query(_source(template), "<pages>", field="value", sys_inputs=inputs)
        if json.loads(pages) == [1]:
            return _pdf(template, data | {"size": size})
    return _pdf(template, data | {"size": _LETTER_SIZES[0]})


def _source(template: str) -> bytes:
    return resources.files("proofapply").joinpath("templates", template).read_bytes()


def _cv(application: Application) -> dict[str, Any]:
    profile = application.profile
    projects = []
    chosen = application.draft.skills
    for item in application.draft.projects:
        claims = [application.claim(name) for name in item.claims]
        projects.append(
            {
                "name": project_title(item.project),
                "link": application.links.get(item.project),
                "period": application.periods.get(item.project, ""),
                "technologies": _technologies(application, item.project),
                "role": None if wrote_all(claims) else "Contributor",
                "bullets": [claim.text for claim in claims],
            }
        )
    return {
        "name": profile.name,
        "contact": [text for text in (profile.location, profile.phone, profile.email) if text],
        "links": list(profile.links),
        "projects": projects,
        "languages": [name for name in chosen if name in LANGUAGES],
        "tools": [name for name in chosen if name not in LANGUAGES],
        "other_skills": list(profile.other_skills),
        "experience": [entry.model_dump() for entry in profile.experience],
        "education": [entry.model_dump() for entry in profile.education],
    }


def _technologies(application: Application, project: str) -> list[str]:
    """What this project uses, starting with what fits the job."""
    found = [skill.technology for skill in application.skills if skill.project == project]
    ordered = [name for name in application.draft.skills if name in found] + found
    return [name for name in dict.fromkeys(ordered) if name != "Git"][:_MAX_TECHNOLOGIES]


def _evidence(application: Application) -> dict[str, Any]:
    used = [application.claim(name) for name in application.draft.claim_ids]
    skills = {skill.technology: skill for skill in application.skills}
    profile = application.profile
    stated = [
        f"{entry.title}, {entry.place} ({entry.dates})"
        for entry in (*profile.education, *profile.experience)
    ]
    return {
        "name": profile.name,
        "job": job_name(application),
        "claims": [
            {
                "text": claim.text,
                "project": claim.project,
                "commit": claim.commit[:12],
                "role": f"The applicant {claim.part}" if claim.part else "",
                "verdict": _verdict(claim),
                "places": [
                    {"where": passage.where, "text": passage.text, "link": passage.link}
                    for passage in passages(claim.evidence)
                ],
            }
            for claim in used
        ],
        "skills": [
            {
                "name": name,
                "project": skills[name].project,
                "place": skills[name].path,
                "link": skills[name].link,
            }
            for name in application.draft.skills
        ],
        "stated": [*stated, *profile.other_skills],
    }


def _verdict(claim: Claim) -> str:
    if claim.verdict == "verified":
        return "Verified: the code supports it"
    return "Checked by an AI model that is not fully tested yet, then approved by the applicant"


# Texts to copy


def job_name(application: Application) -> str:
    title, company = application.job.title, application.job.company
    if title and company:
        return f"{title} at {company}"
    return title or (f"a role at {company}" if company else "this role")


def email(application: Application) -> str:
    profile, job, draft = application.profile, application.job, application.draft
    claims = [application.claim(name) for name in draft.email_claims]
    title = f"the {job.title} role" if job.title else "a role on your team"
    intro = f"I am applying for {title}."
    if draft.opening:
        intro += f" {draft.opening}"
    parts = [
        f"Subject: Application for {job.title or 'a role'}: {profile.name}",
        f"Dear {job.company} team," if job.company else "Dear hiring team,",
        intro,
    ]
    if claims:
        many = len({claim.project for claim in claims}) > 1
        linked = all(_link(claim) for claim in claims)
        parts += [
            f"Here is what my project{'s' if many else ''} can show for this role:",
            # Mail apps break long links. An indented one would leave an empty line behind.
            ("\n\n" if linked else "\n").join(_bullet(claim, application) for claim in claims),
            "Each point links to the exact lines of code. My CV is attached."
            if linked
            else "My CV is attached.",
        ]
    else:
        parts.append("My CV is attached.")
    parts.append("\n".join(["Best regards,", profile.name, *profile.links]))
    return "\n\n".join(parts) + "\n"


def _link(claim: Claim) -> str | None:
    return next((item.link for item in passages(claim.evidence) if item.link), None)


def _bullet(claim: Claim, application: Application) -> str:
    name = project_title(claim.project)
    note = "" if wrote_all([claim]) else " (I contributed to this)"
    link = _link(claim)
    return f"- {name}: {claim.text}{note}" + (f"\n{link}" if link else "")


def linkedin(application: Application) -> str:
    """Short enough for an invitation, so a claim is left out rather than cut."""
    claims = [application.claim(name) for name in application.draft.email_claims]
    start = f"Hello, I am applying for {_short_job(application)}."
    end = "I would be glad to connect."
    for claim in _shortest_first(claims):
        name = project_title(claim.project)
        project = f"My project {name}" if wrote_all([claim]) else f"{name}, which I contributed to,"
        # "Limits each user" becomes "My project limits each user".
        verb = re.match(r"[A-Z][a-z]+s\b", claim.text)
        said = f" {claim.text[0].lower()}{claim.text[1:]}" if verb else f": {claim.text}"
        text = f"{start} {project}{said} {end}".replace(",:", ":")
        if len(text) <= LINKEDIN_LIMIT:
            return text + "\n"
    return f"{start} {end}"[:LINKEDIN_LIMIT] + "\n"


def _short_job(application: Application) -> str:
    title, company = application.job.title, application.job.company
    name = f"the {title} role" if title else "a role"
    return f"{name} at {company}" if company and len(name + company) < 100 else name[:100]


def _shortest_first(claims: Sequence[Claim]) -> list[Claim]:
    """The best claim if it fits, otherwise the shorter ones."""
    return [*claims[:1], *sorted(claims[1:], key=lambda claim: len(claim.text))]
