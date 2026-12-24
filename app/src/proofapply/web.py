"""The web API. For one person on their own computer: it has no accounts yet."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from proofapply_verifier.chat import ChatError
from pydantic import Base64Bytes, BaseModel, ConfigDict, Field, StringConstraints
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .apart import Tell
from .application import NotApprovedError
from .desk import Desk, NotNowError, Status, View
from .export import email, export, linkedin
from .graph import Tools
from .job import Job, Need
from .ledger import Claim, Skill
from .profile import Profile
from .research import Company
from .screenshot import MAX_PICTURES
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
    keep_opening: bool = True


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
    claims: list[Claim]
    """Claims that are in the draft, in order."""
    undecided: list[str]
    turned_down: list[Claim]
    """Suggestions that did not pass the check, so the student can see what is missing."""
    left_out: list[str]
    gaps: list[Need]
    company: Company | None
    draft: DraftView | None


_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline';"
    " script-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
}


def create_app(database: Path, tools: Callable[[Tell], Tools], site: Path | None = None) -> FastAPI:
    desk = Desk(database, tools)

    @asynccontextmanager
    async def life(_: FastAPI) -> AsyncIterator[None]:
        yield
        desk.close()

    app = FastAPI(title="ProofApply", lifespan=life, docs_url=None, redoc_url=None)

    @app.middleware("http")
    async def protect(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        origin = request.headers.get("origin")
        if request.method != "GET" and origin and urlsplit(origin).netloc != request.url.netloc:
            return JSONResponse({"detail": "Requests from other websites are not allowed"}, 403)
        response = await call_next(request)
        response.headers.update(_HEADERS)
        return response

    # Stops other websites from reaching this server through an address of their own.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    def failed(status: int) -> Callable[[Request, Exception], Response]:
        return lambda _, error: JSONResponse({"detail": str(error)}, status)

    app.add_exception_handler(ValueError, failed(422))
    app.add_exception_handler(ChatError, failed(502))
    app.add_exception_handler(NotNowError, failed(409))
    app.add_exception_handler(NotApprovedError, failed(409))
    app.add_exception_handler(KeyError, lambda *_: JSONResponse({"detail": "Not found"}, 404))

    # Ordinary functions, so that slow work does not block the server.

    @app.post("/api/applications", status_code=201)
    def start(new: NewApplication) -> dict[str, str]:
        return {"id": desk.start(new.post, new.profile, new.repositories)}

    @app.post("/api/screenshots")
    def read_pictures(new: Pictures) -> dict[str, str]:
        return {"post": desk.read_pictures(new.pictures)}

    @app.get("/api/details")
    def last_details() -> Details | None:
        last = desk.last_details()
        return Details(profile=last[0], repositories=last[1]) if last else None

    @app.get("/api/applications")
    def show_all() -> list[Summary]:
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
    def move(name: uuid.UUID, to: Move) -> None:
        desk.move(str(name), to.stage)

    @app.delete("/api/applications/{name}", status_code=204)
    def delete(name: uuid.UUID) -> None:
        desk.delete(str(name))

    @app.get("/api/applications/{name}")
    def show(name: uuid.UUID) -> ApplicationView:
        return _view(desk.view(str(name)))

    @app.post("/api/applications/{name}/needs", status_code=202)
    def confirm(name: uuid.UUID, needs: Needs) -> None:
        desk.confirm(str(name), needs.keep)

    @app.post("/api/applications/{name}/claims", status_code=202)
    def decide(name: uuid.UUID, decisions: Decisions) -> None:
        desk.decide(str(name), decisions.claims, keep_opening=decisions.keep_opening)

    @app.post("/api/applications/{name}/retry", status_code=202)
    def retry(name: uuid.UUID) -> None:
        desk.retry(str(name))

    @app.get("/api/applications/{name}/files/{file}")
    def download(name: uuid.UUID, file: str) -> Response:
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

    if site:
        app.mount("/", StaticFiles(directory=site, html=True))
    return app


def _view(view: View) -> ApplicationView:
    application = view.application
    shown = ApplicationView(
        id=view.id,
        status=view.status,
        progress=view.progress,
        job=view.job,
        claims=[],
        undecided=[],
        turned_down=[],
        left_out=[],
        gaps=[],
        company=None,
        draft=None,
    )
    if application is None:
        return shown
    draft = application.draft
    skills = {skill.technology: skill for skill in application.skills}
    ready = view.status is Status.READY
    return shown.model_copy(
        update={
            "claims": [application.claim(name) for name in draft.claim_ids],
            "undecided": [claim.id for claim in application.undecided],
            "turned_down": [claim for claim in application.claims if not claim.passed],
            "left_out": list(application.left_out),
            "gaps": list(application.gaps),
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
