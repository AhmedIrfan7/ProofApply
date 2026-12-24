"""Remembers which applications exist and what became of them."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path


class Stage(StrEnum):
    """What the student did with an application. They change it by hand."""

    DRAFT = "draft"
    APPLIED = "applied"
    INTERVIEW = "interview"
    OFFER = "offer"
    REJECTED = "rejected"


@dataclass(frozen=True)
class Entry:
    id: str
    created: datetime
    stage: Stage


class Tracker:
    def __init__(self, database: Path) -> None:
        self._connection = connect(database)
        self._lock = threading.Lock()
        with self._change() as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS applications"
                " (id TEXT PRIMARY KEY, created TEXT NOT NULL, stage TEXT NOT NULL)"
            )

    def close(self) -> None:
        self._connection.close()

    def add(self, name: str) -> None:
        with self._change() as connection:
            connection.execute(
                "INSERT INTO applications VALUES (?, ?, ?)",
                (name, datetime.now(UTC).isoformat(), Stage.DRAFT),
            )

    def newest_first(self) -> list[Entry]:
        with self._change() as connection:
            rows = connection.execute(
                "SELECT id, created, stage FROM applications ORDER BY created DESC"
            ).fetchall()
        return [
            Entry(name, datetime.fromisoformat(created), Stage(stage))
            for name, created, stage in rows
        ]

    def move(self, name: str, stage: Stage) -> None:
        with self._change() as connection:
            done = connection.execute(
                "UPDATE applications SET stage = ? WHERE id = ?", (stage, name)
            )
            if not done.rowcount:
                raise KeyError(name)

    def remove(self, name: str) -> None:
        with self._change() as connection:
            connection.execute("DELETE FROM applications WHERE id = ?", (name,))

    @contextmanager
    def _change(self) -> Iterator[sqlite3.Connection]:
        with self._lock, self._connection:
            yield self._connection


def connect(database: Path) -> sqlite3.Connection:
    database.touch(mode=0o600)  # It holds personal details, so other users cannot read it.
    connection = sqlite3.connect(database, check_same_thread=False)
    # Overwrite what is deleted. Otherwise the text stays in the file until it is reused.
    connection.execute("PRAGMA secure_delete = ON")
    return connection
