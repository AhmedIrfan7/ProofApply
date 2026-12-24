"""One student's applications in the shared database, and what each of them may cost."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

import psycopg
from pydantic import TypeAdapter

from ..graph import Tools
from ..search import Page, Search
from ..shelf import Work
from ..tracker import Entry, Stage
from .accounts import LimitError
from .database import Connection, Database, one

RUNS_A_DAY = 20
"""An application needs two runs: one to read the job post and one to do the work."""
PICTURES_A_DAY = 24
REWRITES = 2
"""For each free application. The database checks this too."""
MOST_APPLICATIONS = 100
RESERVE = 150_000
"""15 cents: more than one run should ever cost. What was not needed goes back after it."""

_KEEP_SEARCHES_DAYS = 30
_PAGES = TypeAdapter(list[Page])
_USE_OWN_KEY = "You can go on with your own API key"


@dataclass(frozen=True)
class Prices:
    """In dollars for a million tokens, which is the same as millionths of a dollar for one."""

    write_in: float
    write_out: float
    judge_in: float
    judge_out: float

    def cost(self, tools: Tools) -> int:
        """In millionths of a dollar."""
        total = 0.0
        for model, price_in, price_out in (
            (tools.ask, self.write_in, self.write_out),
            (tools.judge, self.judge_in, self.judge_out),
        ):
            total += getattr(model, "tokens_in", 0) * price_in
            total += getattr(model, "tokens_out", 0) * price_out
        return math.ceil(total)


class HostedShelf:
    """``own_key`` says whether the student sent their own key with this request."""

    def __init__(self, database: Database, student: UUID, prices: Prices, own_key: bool) -> None:
        self._database = database
        self._student = student
        self._prices = prices
        self._own_key = own_key
        self.saver = database.saver(student)

    def add(self, name: str) -> None:
        with self._database.lend(self._student) as connection:
            there = one(connection.execute("SELECT count(*) AS n FROM applications"))["n"]
            if there >= MOST_APPLICATIONS:
                raise LimitError("Delete an old application first. You can keep 100")
            connection.execute(
                "INSERT INTO applications (id, student, stage, own_key) VALUES (%s, %s, %s, %s)",
                (name, self._student, Stage.DRAFT, self._own_key),
            )

    def newest_first(self) -> list[Entry]:
        with self._database.lend(self._student) as connection:
            rows = connection.execute(
                "SELECT id, created, stage FROM applications ORDER BY created DESC"
            ).fetchall()
        return [Entry(row["id"], row["created"], Stage(row["stage"])) for row in rows]

    def move(self, name: str, stage: Stage) -> None:
        with self._database.lend(self._student) as connection:
            done = connection.execute(
                "UPDATE applications SET stage = %s WHERE id = %s", (stage, name)
            )
            if not done.rowcount:
                raise KeyError(name)

    def remove(self, name: str, company: str) -> None:
        with self._database.lend(self._student) as connection:
            connection.execute("DELETE FROM applications WHERE id = %s", (name,))

    def begin(self, name: str, work: Work) -> None:
        """Take a free application or a rewrite, and some money, before any AI model is asked.

        All of it happens in one transaction, so many clicks at once cannot get more.
        """
        with self._database.lend(self._student) as connection:
            count_today(connection, "runs", 1, RUNS_A_DAY)
            if self._own_key:
                return
            row = one(
                connection.execute(
                    "SELECT own_key, counted, rewrites FROM applications WHERE id = %s FOR UPDATE",
                    (name,),
                )
            )
            if row["own_key"]:
                raise LimitError("You started this with your own API key. Enter it again to go on")
            if work is Work.REWRITE:
                if row["rewrites"] >= REWRITES:
                    raise LimitError(f"You have used both rewrites. {_USE_OWN_KEY}")
                connection.execute(
                    "UPDATE applications SET rewrites = rewrites + 1 WHERE id = %s", (name,)
                )
            elif not row["counted"]:
                done = connection.execute(
                    "UPDATE invites SET remaining = remaining - 1"
                    " WHERE student = %s AND remaining > 0",
                    (self._student,),
                )
                if not done.rowcount:
                    raise LimitError(f"You have no free applications left. {_USE_OWN_KEY}")
                connection.execute("UPDATE applications SET counted = true WHERE id = %s", (name,))
            take_money(connection, RESERVE)
            connection.execute(
                "UPDATE applications SET reserved = %s WHERE id = %s", (RESERVE, name)
            )

    def end(self, name: str, work: Work, tools: Tools | None, *, worked: bool) -> None:
        """Give back the money that was not used, and what we took if it did not work."""
        if self._own_key:
            return
        cost = self._prices.cost(tools) if tools else 0
        with self._database.lend(self._student) as connection:
            row = connection.execute(
                "SELECT reserved FROM applications WHERE id = %s FOR UPDATE", (name,)
            ).fetchone()
            # The student may have deleted everything while we worked. The money was still spent.
            settle(connection, row["reserved"] if row else RESERVE, cost)
            connection.execute("UPDATE applications SET reserved = 0 WHERE id = %s", (name,))
            if worked or not row:
                return
            if work is Work.REWRITE:
                connection.execute(
                    "UPDATE applications SET rewrites = rewrites - 1 WHERE id = %s", (name,)
                )
                return
            connection.execute("UPDATE applications SET counted = false WHERE id = %s", (name,))
            connection.execute(
                "UPDATE invites SET remaining = least(remaining + 1, 3) WHERE student = %s",
                (self._student,),
            )

    def rewrites_left(self, name: str) -> int | None:
        if self._own_key:
            return None
        with self._database.lend(self._student) as connection:
            row = one(
                connection.execute(
                    "SELECT own_key, rewrites FROM applications WHERE id = %s", (name,)
                )
            )
        return None if row["own_key"] else REWRITES - row["rewrites"]

    def begin_pictures(self, number: int) -> None:
        """Reading a screenshot also costs money, so it needs a free application in reserve."""
        with self._database.lend(self._student) as connection:
            count_today(connection, "pictures", number, PICTURES_A_DAY)
            if self._own_key:
                return
            row = connection.execute(
                "SELECT FROM invites WHERE student = %s AND remaining > 0", (self._student,)
            ).fetchone()
            if row is None:
                raise LimitError(f"You have no free applications left. {_USE_OWN_KEY}")
            take_money(connection, RESERVE)

    def end_pictures(self, tools: Tools) -> None:
        if not self._own_key:
            with self._database.lend(self._student) as connection:
                settle(connection, RESERVE, self._prices.cost(tools))

    def through(self, search: Search) -> Search:
        """Students share these results. They hold what the web says, and not who asked."""

        def find(query: str) -> list[Page]:
            query = " ".join(query.casefold().split())
            with self._database.lend() as connection:
                connection.execute(
                    "DELETE FROM searches WHERE saved < now() - make_interval(days => %s)",
                    (_KEEP_SEARCHES_DAYS,),
                )
                row = connection.execute(
                    "SELECT pages FROM searches WHERE query = %s", (query,)
                ).fetchone()
            if row:
                return _PAGES.validate_json(row["pages"])
            pages = search(query)
            with self._database.lend() as connection:
                connection.execute(
                    "INSERT INTO searches (query, pages) VALUES (%s, %s)"
                    " ON CONFLICT (query) DO UPDATE SET pages = excluded.pages, saved = now()",
                    (query, _PAGES.dump_json(list(pages)).decode()),
                )
            return pages

        return find


def count_today(
    connection: Connection, what: Literal["runs", "pictures"], number: int, most: int
) -> None:
    """Counts for the student that this connection was lent to."""
    connection.execute("DELETE FROM days WHERE today < current_date")
    row = one(
        connection.execute(
            psycopg.sql.SQL(
                "INSERT INTO days (student, {column}) VALUES (this_student(), %s)"
                " ON CONFLICT (student) DO UPDATE SET {column} = days.{column} + excluded.{column}"
                " RETURNING {column} AS used"
            ).format(column=psycopg.sql.Identifier(what)),
            (number,),
        )
    )
    if row["used"] > most:  # This also undoes the counting.
        raise LimitError("This is enough for one day. Please come back tomorrow")


def take_money(connection: Connection, amount: int) -> None:
    done = connection.execute(
        "UPDATE purse SET spent = spent + %(amount)s WHERE spent + %(amount)s <= most",
        {"amount": amount},
    )
    if not done.rowcount:
        raise LimitError(f"The money for free applications is used up. {_USE_OWN_KEY}")


def settle(connection: Connection, reserved: int, cost: int) -> None:
    connection.execute("UPDATE purse SET spent = greatest(spent - %s + %s, 0)", (reserved, cost))
