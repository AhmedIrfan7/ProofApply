"""Signing in with GitHub. We ask once who the student is, then give the access back."""

from __future__ import annotations

import base64
import hashlib
import http.client
import json
import re
import urllib.error
import urllib.request
from contextlib import suppress
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote, urlencode

_MOST_REPLY = 5_000_000
_LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")
_REPOSITORY = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+")


class SignInError(ValueError):
    pass


@dataclass(frozen=True)
class Visitor:
    """What GitHub says about whoever just signed in."""

    github_id: int
    login: str
    name: str
    emails: tuple[str, ...]
    """Only the ones GitHub has checked, so nobody can claim another person's commits."""
    repositories: tuple[str, ...]
    """Public ones, the most recently changed first."""


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_: object) -> None:
        return None


@dataclass(frozen=True)
class GitHub:
    client_id: str
    client_secret: str = field(repr=False)
    site: str = "https://github.com"
    api: str = "https://api.github.com"

    def address(self, state: str, proof: str, back: str) -> str:
        """Where the student signs in. ``proof`` stays with us until they come back."""
        digest = hashlib.sha256(proof.encode()).digest()
        question = {
            "client_id": self.client_id,
            "redirect_uri": back,
            "scope": "user:email",
            "state": state,
            "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
            "code_challenge_method": "S256",
        }
        return f"{self.site}/login/oauth/authorize?{urlencode(question)}"

    def visitor(self, code: str, proof: str, back: str) -> Visitor:
        answer = self._send(
            f"{self.site}/login/oauth/access_token",
            {
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "code": code,
                "redirect_uri": back,
                "code_verifier": proof,
            },
        )
        token = answer.get("access_token") if isinstance(answer, dict) else None
        if not isinstance(token, str) or not token:
            raise SignInError("GitHub did not accept this sign-in. Please try again")
        try:
            return self._ask_about(token)
        finally:
            self._give_back(token)

    def _ask_about(self, token: str) -> Visitor:
        user = self._send(f"{self.api}/user", token=token)
        try:
            number, login = int(user["id"]), str(user["login"])
            if not _LOGIN.fullmatch(login):
                raise ValueError(login)
            emails = self._send(f"{self.api}/user/emails", token=token)
            projects = self._send(
                f"{self.api}/users/{quote(login)}/repos?sort=pushed&per_page=100", token=token
            )
            return Visitor(
                number,
                login,
                " ".join(str(user.get("name") or login).split())[:200],
                tuple(
                    str(item["email"]).casefold()
                    for item in emails
                    if item["verified"] is True and len(item["email"]) < 300
                ),
                tuple(
                    item["html_url"]
                    for item in projects
                    if item["private"] is False
                    and item["size"] > 0
                    and _REPOSITORY.fullmatch(item["html_url"])
                ),
            )
        except (LookupError, TypeError, ValueError):
            raise SignInError("GitHub sent something unexpected. Please try again") from None

    def _give_back(self, token: str) -> None:
        both = f"{self.client_id}:{self.client_secret}".encode()
        with suppress(SignInError):  # We forget it anyway, and it ends by itself.
            self._send(
                f"{self.api}/applications/{quote(self.client_id)}/token",
                {"access_token": token},
                method="DELETE",
                authorization=f"Basic {base64.b64encode(both).decode()}",
            )

    def _send(
        self,
        address: str,
        body: dict[str, str] | None = None,
        *,
        token: str | None = None,
        method: str | None = None,
        authorization: str | None = None,
    ) -> Any:
        headers = {"Accept": "application/json", "User-Agent": "proofapply"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if authorization:
            headers["Authorization"] = authorization
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        request = urllib.request.Request(  # noqa: S310 - the address is ours
            address, data, headers, method=method
        )
        opener = urllib.request.build_opener(_NoRedirects())
        try:
            with opener.open(request, timeout=15) as response:
                text = response.read(_MOST_REPLY)
            return json.loads(text) if text else None
        except (OSError, http.client.HTTPException, ValueError):
            # Never repeat what was sent: it holds a secret.
            raise SignInError("Could not reach GitHub. Please try again") from None
