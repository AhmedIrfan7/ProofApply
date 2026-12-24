"""Turns IDs, codes and tokens into something that cannot be turned back without our secret."""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass, field
from uuid import UUID


@dataclass(frozen=True)
class Scramble:
    secret: str = field(repr=False)

    def __post_init__(self) -> None:
        if len(self.secret) < 32:
            raise ValueError("PROOFAPPLY_SECRET needs at least 32 characters")

    def _do(self, kind: str, text: str) -> bytes:
        return hmac.digest(self.secret.encode(), f"{kind}:{text}".encode(), hashlib.sha256)

    def student(self, github_id: int) -> UUID:
        """The number never changes, even when the student changes their GitHub name."""
        return UUID(bytes=self._do("student", str(github_id))[:16])

    def invite(self, code: str) -> bytes:
        return self._do("invite", code.strip().casefold())

    def session(self, token: str) -> bytes:
        return self._do("session", token)
