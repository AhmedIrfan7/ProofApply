"""Who a student is, and what they may still use."""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from uuid import UUID

import psycopg

from .database import Database, one
from .github import Visitor
from .scramble import Scramble

SESSION_DAYS = 7


class LimitError(RuntimeError):
    """A limit was reached. The message says what the student can do."""


@dataclass(frozen=True)
class Student:
    id: UUID
    login: str
    name: str
    emails: tuple[str, ...]
    repositories: tuple[str, ...]
    free: int | None
    """Free applications that are left. None without an invite."""


class Accounts:
    def __init__(self, database: Database, scramble: Scramble) -> None:
        self._database = database
        self._scramble = scramble

    def sign_in(self, visitor: Visitor) -> str:
        """The secret text for the browser. We only keep a scrambled form of it."""
        student, token = self._scramble.student(visitor.github_id), secrets.token_urlsafe(32)
        with self._database.lend(student) as connection:
            connection.execute(
                "INSERT INTO students (id, login, name, emails, repositories)"
                " VALUES (%s, %s, %s, %s, %s) ON CONFLICT (id) DO UPDATE SET"
                " login = excluded.login, name = excluded.name, emails = excluded.emails,"
                " repositories = excluded.repositories",
                (
                    student,
                    visitor.login,
                    visitor.name,
                    list(visitor.emails),
                    list(visitor.repositories),
                ),
            )
            connection.execute("DELETE FROM sessions WHERE expires < now()")
            connection.execute(
                "INSERT INTO sessions VALUES (%s, %s, now() + make_interval(days => %s))",
                (self._scramble.session(token), student, SESSION_DAYS),
            )
        return token

    def find(self, token: str) -> Student | None:
        with self._database.lend() as connection:
            row = connection.execute(
                "SELECT student FROM sessions WHERE token = %s AND expires > now()",
                (self._scramble.session(token),),
            ).fetchone()
        return self.student(row["student"]) if row else None

    def student(self, student: UUID) -> Student:
        with self._database.lend(student) as connection:
            row = one(
                connection.execute(
                    "SELECT login, name, emails, repositories, (SELECT remaining FROM invites"
                    " WHERE student = students.id) AS free FROM students"
                )
            )
        return Student(
            student,
            row["login"],
            row["name"],
            tuple(row["emails"]),
            tuple(row["repositories"]),
            row["free"],
        )

    def sign_out(self, token: str) -> None:
        with self._database.lend() as connection:
            connection.execute(
                "DELETE FROM sessions WHERE token = %s", (self._scramble.session(token),)
            )

    def use_invite(self, student: UUID, code: str) -> None:
        try:
            with self._database.lend(student) as connection:
                done = connection.execute(
                    "UPDATE invites SET student = %s WHERE code = %s AND student IS NULL",
                    (student, self._scramble.invite(code)),
                )
                if not done.rowcount:
                    raise LimitError("This code is wrong, or someone has used it already")
        except psycopg.errors.UniqueViolation:
            raise LimitError("You have used a code already. Each student gets one") from None

    def delete(self, student: UUID) -> None:
        """Everything about the student, except how many free applications they used."""
        with self._database.lend(student) as connection:
            connection.execute("DELETE FROM students")
