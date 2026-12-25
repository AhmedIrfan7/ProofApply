"""The web API. What happens in it is decided at the desk of whoever asks."""

from __future__ import annotations

import base64
import hashlib
import re
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from proofapply_verifier.chat import ChatError
from pydantic import Base64Bytes, BaseModel, ConfigDict, Field, StringConstraints
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .apart import Tell
from .application import Answer, NotApprovedError
from .crew import Crew, NotNowError
from .desk import Desk, Status, View
from .door import Door
from .export import email, export, linkedin
from .graph import Tools
from .job import Job
from .ledger import Claim, Skill, passages
from .profile import Profile
from .questions import ask_about
from .research import Company
from .screenshot import MAX_PICTURES
from .shelf import LocalShelf
from .tracker import Stage
from .write import DraftProject

_TYPES = {".pdf": "application/pdf", ".txt": "text/plain; charset=utf-8"}
Address = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewApplication(_Body):
    post: str
    profile: Profile
    repositories: list[Address]


class Pictures(_Body):
    pictures: Annotated[list[Base64Bytes], Field(max_length=MAX_PICTURES)]


class Details(BaseModel):
    profile: Profile
    repositories: list[str]


class Needs(_Body):
    keep: list[str]


class Decisions(_Body):
    claims: dict[str, bool]
    keep_opening: bool | None = None


class Wish(_Body):
    """What should be different in another version. May be empty."""

    wish: str = ""


class Move(_Body):
    stage: Stage


class Summary(BaseModel):
    """One line in the list of applications."""

    id: str
    created: datetime
    stage: Stage
    status: Status
    title: str
    company: str


class PassageView(BaseModel):
    where: str
    text: str
    link: str | None


class ClaimView(BaseModel):
    id: str
    project: str
    text: str
    reason: str
    part: str
    """What the student did, to follow "You". Empty if nobody knows."""
    passages: list[PassageView]
    questions: list[str]
    """What an interviewer may ask about it. Only for claims that passed the check."""

    @classmethod
    def of(cls, claim: Claim, questions: Sequence[str] = ()) -> ClaimView:
        return cls(
            id=claim.id,
            project=claim.project,
            text=claim.text,
            reason=claim.reason,
            part=claim.part,
            passages=[
                PassageView(where=item.where, text=item.text, link=item.link)
                for item in passages(claim.evidence)
            ],
            questions=list(questions),
        )


class DraftView(BaseModel):
    projects: list[DraftProject]
    skills: list[Skill]
    opening: str
    email: str
    linkedin: str


class ApplicationView(BaseModel):
    id: str
    status: Status
    progress: str
    job: Job | None
    claims: list[ClaimView]
    """Claims that are in the draft, in order."""
    undecided: list[str]
    spare: list[ClaimView]
    """Claims that passed the check, but are not in the draft. The student may add them."""
    waiting_opening: str
    """The free sentence of the email, until the student has accepted or refused it."""
    can_rewrite: bool
    rewrites_left: int | None
    """None if there is no limit."""
    turned_down: list[ClaimView]
    """Suggestions that did not pass the check, so the student can see what is missing."""
    left_out: list[str]
    answers: list[Answer]
    """What shows each need of the job."""
    company: Company | None
    draft: DraftView | None


_ALLOWED = (
    "default-src 'self'; script-src 'self'{scripts}; style-src 'self' 'unsafe-inline';"
    " object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
)
_INLINE = re.compile(rb"<script(?![^>]*\ssrc=)[^>]*>(.*?)</script>", re.DOTALL)
_HEADERS = {
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
}


def create_app(database: Path, tools: Callable[[Tell], Tools], site: Path | None = None) -> FastAPI:
    """The website for one person on their own computer. It needs no accounts."""
    shelf, crew = LocalShelf(database), Crew()
    desk = Desk(shelf, tools, crew)

    def close() -> None:
        crew.close()
        shelf.close()

    app = new_app(lambda _: desk, close, ["127.0.0.1", "localhost"])

    @app.get("/api/me")
    def me() -> dict[str, bool]:
        return {"hosted": False}

    add_site(app, site)
    return app


def _desk(request: Request) -> Desk:
    """The desk of the student who sent this request."""
    desk: Desk = request.app.state.desk(request)
    return desk


TheirDesk = Annotated[Desk, Depends(_desk)]


def new_app(
    desk: Callable[[Request], Desk],
    close: Callable[[], None],
    hosts: Sequence[str],
    origin: str | None = None,
) -> FastAPI:
    """With ``origin``, every change has to come from a page of exactly that website."""

    @asynccontextmanager
    async def life(_: FastAPI) -> AsyncIterator[None]:
        yield
        close()

    app = FastAPI(title="ProofApply", lifespan=life, docs_url=None, redoc_url=None)
    app.state.desk = desk
    app.state.allowed = _ALLOWED.format(scripts="")

    @app.middleware("http")
    async def protect(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        sender = request.headers.get("origin")
        if origin:
            allowed = sender == origin
        else:
            allowed = not sender or urlsplit(sender).netloc == request.url.netloc
        if request.method not in ("GET", "HEAD") and not allowed:
            return JSONResponse({"detail": "Requests from other websites are not allowed"}, 403)
        response = await call_next(request)
        response.headers.update(_HEADERS)
        response.headers["Content-Security-Policy"] = app.state.allowed
        if origin:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    # Stops other websites from reaching this server through an address of their own.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(hosts))
    app.add_middleware(Door)  # Added last, so it comes first.

    def failed(status: int) -> Callable[[Request, Exception], Response]:
        return lambda _, error: JSONResponse({"detail": str(error)}, status)

    app.add_exception_handler(ValueError, failed(422))
    app.add_exception_handler(ChatError, failed(502))
    app.add_exception_handler(NotNowError, failed(409))
    app.add_exception_handler(NotApprovedError, failed(409))
    app.add_exception_handler(KeyError, lambda *_: JSONResponse({"detail": "Not found"}, 404))

    # Ordinary functions, so that slow work does not block the server.

    @app.post("/api/applications", status_code=201)
    def start(desk: TheirDesk, new: NewApplication) -> dict[str, str]:
        return {"id": desk.start(new.post, new.profile, new.repositories)}

    @app.post("/api/screenshots")
    def read_pictures(desk: TheirDesk, new: Pictures) -> dict[str, str]:
        return {"post": desk.read_pictures(new.pictures)}

    @app.get("/api/details")
    def last_details(desk: TheirDesk) -> Details | None:
        last = desk.last_details()
        return Details(profile=last[0], repositories=last[1]) if last else None

    @app.get("/api/applications")
    def show_all(desk: TheirDesk) -> list[Summary]:
        return [
            Summary(
                id=entry.id,
                created=entry.created,
                stage=entry.stage,
                status=view.status,
                title=view.job.title if view.job else "",
                company=view.job.company if view.job else "",
            )
            for entry, view in desk.all()
        ]

    @app.post("/api/applications/{name}/stage", status_code=204)
    def move(desk: TheirDesk, name: uuid.UUID, to: Move) -> None:
        desk.move(str(name), to.stage)

    @app.delete("/api/applications/{name}", status_code=204)
    def delete(desk: TheirDesk, name: uuid.UUID) -> None:
        desk.delete(str(name))

    @app.get("/api/applications/{name}")
    def show(desk: TheirDesk, name: uuid.UUID) -> ApplicationView:
        view = desk.view(str(name))
        return _view(view, desk.rewrites_left(view.id) if view.application else None)

    @app.post("/api/applications/{name}/needs", status_code=202)
    def confirm(desk: TheirDesk, name: uuid.UUID, needs: Needs) -> None:
        desk.confirm(str(name), needs.keep)

    @app.post("/api/applications/{name}/claims", status_code=202)
    def decide(desk: TheirDesk, name: uuid.UUID, decisions: Decisions) -> None:
        desk.decide(str(name), decisions.claims, keep_opening=decisions.keep_opening)

    @app.post("/api/applications/{name}/rewrite", status_code=202)
    def rewrite(desk: TheirDesk, name: uuid.UUID, wish: Wish) -> None:
        desk.rewrite(str(name), wish.wish)

    @app.post("/api/applications/{name}/retry", status_code=202)
    def retry(desk: TheirDesk, name: uuid.UUID) -> None:
        desk.retry(str(name))

    @app.get("/api/applications/{name}/files/{file}")
    def download(desk: TheirDesk, name: uuid.UUID, file: str) -> Response:
        application = desk.view(str(name)).application
        if application is None:
            raise HTTPException(404, "Not found")
        files = export(application)  # Fails unless every claim is approved.
        if file not in files:
            raise HTTPException(404, "Not found")
        return Response(
            files[file],
            media_type=_TYPES[Path(file).suffix],
            headers={"Content-Disposition": f'attachment; filename="{file}"'},
        )

    return app


def add_site(app: FastAPI, site: Path | None) -> None:
    """Comes last, because it answers every address that nothing else has answered."""
    if site is None:
        return
    # Our pages hold short scripts. Browsers run exactly these and no others, so text from a
    # job post or a project can never become a script, whatever else goes wrong.
    scripts = {
        base64.b64encode(hashlib.sha256(script).digest()).decode()
        for page in site.rglob("*.html")
        for script in _INLINE.findall(page.read_bytes())
    }
    app.state.allowed = _ALLOWED.format(
        scripts="".join(f" 'sha256-{script}'" for script in sorted(scripts))
    )
    app.mount("/", StaticFiles(directory=site, html=True))


def _view(view: View, rewrites_left: int | None) -> ApplicationView:
    application = view.application
    shown = ApplicationView(
        id=view.id,
        status=view.status,
        progress=view.progress,
        job=view.job,
        claims=[],
        undecided=[],
        spare=[],
        waiting_opening="",
        can_rewrite=False,
        rewrites_left=rewrites_left,
        turned_down=[],
        left_out=[],
        answers=[],
        company=None,
        draft=None,
    )
    if application is None:
        return shown
    draft = application.draft
    skills = {skill.technology: skill for skill in application.skills}
    ready = view.status is Status.READY
    used = [application.claim(name) for name in draft.claim_ids]
    questions = ask_about([*used, *application.spare])
    return shown.model_copy(
        update={
            "claims": [ClaimView.of(claim, questions[claim.id]) for claim in used],
            "undecided": [claim.id for claim in application.undecided],
            "spare": [ClaimView.of(claim, questions[claim.id]) for claim in application.spare],
            "waiting_opening": application.waiting_opening,
            "can_rewrite": bool(application.usable) and rewrites_left != 0,
            "turned_down": [
                ClaimView.of(claim) for claim in application.claims if not claim.passed
            ],
            "left_out": list(application.left_out),
            "answers": list(application.answers),
            "company": application.company,
            "draft": DraftView(
                projects=[
                    DraftProject(project=item.project, claims=item.claims)
                    for item in draft.projects
                ],
                skills=[skills[name] for name in draft.skills],
                opening=draft.opening,
                email=email(application) if ready else "",
                linkedin=linkedin(application) if ready else "",
            ),
        }
    )
