"""The website for many students."""

from __future__ import annotations

import hmac
import secrets
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, StringConstraints

from ..apart import Tell
from ..crew import Crew
from ..desk import Desk
from ..graph import Tools
from ..profile import Profile
from ..screenshot import read_screenshots
from ..web import add_site, new_app
from .accounts import SESSION_DAYS, Accounts, LimitError, Student
from .database import Database
from .github import GitHub, SignInError
from .scramble import Scramble
from .services import SERVICES, OwnKey
from .shelf import HostedShelf, Prices

# Browsers only accept a name that starts like this over https and from this exact website.
_SESSION = "__Host-session"
_SIGN_IN = "__Host-sign-in"


@dataclass(frozen=True)
class Settings:
    origin: str
    """The address that students see, such as https://proofapply.example."""
    database: str = field(repr=False)
    """Signs in as proofapply_app, which can only see one student at a time."""
    scramble: Scramble
    github: GitHub
    tools: Callable[[Tell], Tools]
    """New ones for each run, with our own keys. They count what the run used."""
    prices: Prices
    workers: int = 2

    def __post_init__(self) -> None:
        parts = urlsplit(self.origin)
        if parts.scheme != "https" and parts.hostname != "localhost":
            raise ValueError("The address of the website must start with https://")
        if self.origin != f"{parts.scheme}://{parts.netloc}":
            raise ValueError("Give the address of the website without a path or a final slash")


class HostedDesk(Desk):
    def __init__(
        self,
        shelf: HostedShelf,
        tools: Callable[[Tell], Tools],
        crew: Crew,
        student: Student,
    ) -> None:
        super().__init__(shelf, tools, crew, str(student.id))
        self._hosted_shelf = shelf
        self._who = student

    def start(self, post: str, profile: Profile, addresses: Sequence[str]) -> str:
        """GitHub says which commits are the student's. What they type does not count."""
        known = {"github_login": self._who.login, "commit_emails": self._who.emails}
        return super().start(post, profile.model_copy(update=known), addresses)

    def read_pictures(self, pictures: Sequence[bytes]) -> str:
        name = f"pictures of {self._who.id}"
        self._crew.hold(name, str(self._who.id))
        try:
            self._hosted_shelf.begin_pictures(len(pictures))
            tools = self._tools(lambda _: None)
            try:
                return read_screenshots(pictures, tools.ask)
            finally:
                self._hosted_shelf.end_pictures(tools)
        finally:
            self._crew.let_go(name, forget=True)


class _Invite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: Annotated[str, StringConstraints(max_length=100)]


class Me(BaseModel):
    hosted: bool = True
    services: list[str] = list(SERVICES)
    login: str | None = None
    """None before signing in."""
    name: str = ""
    emails: list[str] = []
    repositories: list[str] = []
    free: int | None = None


def create_hosted_app(settings: Settings, site: Path | None = None) -> FastAPI:
    database = Database(settings.database)
    database.open()
    accounts = Accounts(database, settings.scramble)
    crew = Crew(settings.workers, most_waiting=20)
    back = f"{settings.origin}/api/signed-in"

    def find(request: Request) -> Student | None:
        token = request.cookies.get(_SESSION)
        return accounts.find(token) if token else None

    def signed_in(request: Request) -> Student:
        student = find(request)
        if student is None:
            raise HTTPException(401, "Sign in first")
        return student

    def desk(request: Request) -> Desk:
        student, own = signed_in(request), OwnKey.read(request.headers)

        def tools(tell: Tell) -> Tools:
            ours = settings.tools(tell)
            if own is None:
                return ours
            ask, judge = own.models()
            return replace(ours, ask=ask, judge=judge)

        shelf = HostedShelf(database, student.id, settings.prices, own_key=own is not None)
        return HostedDesk(shelf, tools, crew, student)

    def close() -> None:
        crew.close()
        database.close()

    host = urlsplit(settings.origin).hostname or ""
    app = new_app(desk, close, [host], settings.origin)
    app.add_exception_handler(LimitError, lambda _, e: JSONResponse({"detail": str(e)}, 403))
    app.add_exception_handler(SignInError, lambda *_: RedirectResponse("/#sign-in-failed", 303))
    # FastAPI reads this name when it adds the routes below.
    who = Depends(signed_in)

    @app.get("/api/me")
    def me(request: Request) -> Me:
        student = find(request)
        if student is None:
            return Me()
        return Me(
            login=student.login,
            name=student.name,
            emails=list(student.emails),
            repositories=list(student.repositories),
            free=student.free,
        )

    @app.get("/api/sign-in")
    def sign_in() -> Response:
        state, proof = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
        response = RedirectResponse(settings.github.address(state, proof, back), 303)
        _set_cookie(response, _SIGN_IN, f"{state}.{proof}", 600)
        return response

    @app.get("/api/signed-in")
    def signed_in_at_github(request: Request, code: str = "", state: str = "") -> Response:
        expected, _, proof = request.cookies.get(_SIGN_IN, "").partition(".")
        if not (code and expected and hmac.compare_digest(expected.encode(), state.encode())):
            raise SignInError("This sign-in did not start here")
        token = accounts.sign_in(settings.github.visitor(code, proof, back))
        response = RedirectResponse("/", 303)
        _set_cookie(response, _SIGN_IN, "", 0)
        _set_cookie(response, _SESSION, token, SESSION_DAYS * 86400)
        return response

    @app.post("/api/sign-out", status_code=204)
    def sign_out(request: Request, response: Response) -> None:
        accounts.sign_out(request.cookies.get(_SESSION, ""))
        _set_cookie(response, _SESSION, "", 0)

    @app.post("/api/invite", status_code=204)
    def use_invite(invite: _Invite, student: Student = who) -> None:
        accounts.use_invite(student.id, invite.code)

    @app.delete("/api/me", status_code=204)
    def delete_everything(response: Response, student: Student = who) -> None:
        accounts.delete(student.id)
        _set_cookie(response, _SESSION, "", 0)

    add_site(app, site)
    return app


def _set_cookie(response: Response, name: str, value: str, seconds: int) -> None:
    response.set_cookie(
        name, value, max_age=seconds, path="/", secure=True, httponly=True, samesite="lax"
    )
