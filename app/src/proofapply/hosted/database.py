"""One Postgres database for all students. It hides every row that is not the student's own."""

from __future__ import annotations

import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from importlib.resources import files
from typing import Any, cast
from uuid import UUID

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool

FREE_PLACES = 40
FREE_EACH = 3
_HIDDEN = ("students", "applications", "checkpoints", "checkpoint_blobs", "checkpoint_writes")

Connection = psycopg.Connection[DictRow]


class UnsafeDatabaseError(ValueError):
    """The app could see the rows of every student."""


class Database:
    """Lends connections. Each one works in a transaction and forgets the student after it."""

    def __init__(self, address: str, most: int = 5) -> None:
        self._pool = ConnectionPool(
            address,
            connection_class=cast(type[Connection], psycopg.Connection),
            min_size=0,
            max_size=most,
            max_idle=60,
            # No prepared statements: a shared pool in front of the database cannot keep them.
            kwargs={"row_factory": dict_row, "prepare_threshold": None, "connect_timeout": 15},
            check=ConnectionPool.check_connection,
            open=False,
        )

    def open(self) -> None:
        self._pool.open()
        try:
            self._check()
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        self._pool.close()

    def _check(self) -> None:
        with self.lend() as connection:
            for table in _HIDDEN:
                row = connection.execute("SELECT row_security_active(%s) AS on", (table,))
                if not one(row)["on"]:
                    raise UnsafeDatabaseError(
                        "This database user can see every student's data."
                        " Use a user that only has the role proofapply_app"
                    )

    @contextmanager
    def lend(self, student: UUID | None = None) -> Iterator[Connection]:
        with self._pool.connection() as connection, connection.transaction():
            connection.execute(
                "SELECT set_config('app.student', %s, true)", (str(student) if student else "",)
            )
            yield connection

    def saver(self, student: UUID) -> PostgresSaver:
        return PostgresSaver(_OwnRows(self, student))


class _OwnRows(ConnectionPool[Connection]):
    """What LangGraph gets instead of a pool: it can only reach one student's rows."""

    def __init__(self, database: Database, student: UUID) -> None:
        super().__init__(open=False, min_size=0, max_size=1)
        self._database = database
        self._student = student

    @contextmanager
    def connection(self, timeout: float | None = None) -> Iterator[Connection]:
        with self._database.lend(self._student) as connection:
            yield connection


def one(cursor: psycopg.Cursor[DictRow]) -> DictRow:
    row = cursor.fetchone()
    if row is None:
        raise KeyError("No such row")
    return row


# Only the owner of the database runs what follows.


def set_up(owner_address: str, password: str | None = None) -> None:
    """Create or update the tables. ``password`` lets the app's own user sign in."""
    with _as_owner(owner_address) as connection:
        PostgresSaver(connection).setup()
        text = files(__package__).joinpath("schema.sql").read_text(encoding="utf-8")
        with connection.transaction():
            connection.execute(psycopg.sql.SQL(text))
            if password:
                connection.execute(
                    psycopg.sql.SQL("ALTER ROLE proofapply_app LOGIN PASSWORD {}").format(
                        psycopg.sql.Literal(password)
                    )
                )


def new_invites(owner_address: str, number: int, scramble: Any) -> list[str]:
    """Codes that nobody can read again later. There are never more than 40 in total."""
    codes = ["-".join(secrets.token_hex(3) for _ in range(4)) for _ in range(number)]
    with _as_owner(owner_address) as connection, connection.transaction():
        connection.execute("LOCK TABLE invites IN EXCLUSIVE MODE")
        there = one(connection.execute("SELECT count(*) AS n FROM invites"))["n"]
        if number < 1 or there + number > FREE_PLACES:
            raise ValueError(f"There are {there} codes, and {FREE_PLACES} is the most")
        for code in codes:
            connection.execute("INSERT INTO invites (code) VALUES (%s)", (scramble(code),))
    return codes


@contextmanager
def _as_owner(address: str) -> Iterator[Connection]:
    connection = cast(
        Connection,
        psycopg.connect(address, autocommit=True, row_factory=cast(Any, dict_row)),
    )
    with connection:
        yield connection
