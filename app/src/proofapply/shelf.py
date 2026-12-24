"""Where the applications of one student are kept. On their own computer it is one file."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any, Protocol

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.sqlite import SqliteSaver

from .graph import Tools
from .research import names
from .search import SavedSearches, Search
from .tracker import Entry, Stage, Tracker, connect


class Shelf(Protocol):
    @property
    def saver(self) -> BaseCheckpointSaver[Any]: ...

    def add(self, name: str) -> None: ...

    def newest_first(self) -> Sequence[Entry]: ...

    def move(self, name: str, stage: Stage) -> None: ...

    def remove(self, name: str, company: str) -> None:
        """Delete everything about one application."""

    def begin(self, name: str) -> None:
        """Called before work that asks an AI model. An error here stops it."""

    def end(self, name: str, tools: Tools | None, *, worked: bool) -> None:
        """Called after that work. There are no tools if they could not even be made."""

    def through(self, search: Search) -> Search:
        """The same search, but answers that we already have are not asked for again."""


class LocalShelf:
    def __init__(self, database: Path) -> None:
        self._connection = connect(database)
        self._tracker = Tracker(database)
        self._searches = SavedSearches(database)
        self.saver = SqliteSaver(self._connection)
        self.add = self._tracker.add
        self.newest_first = self._tracker.newest_first
        self.move = self._tracker.move
        self.through = self._searches.through

    def remove(self, name: str, company: str) -> None:
        self.saver.delete_thread(name)
        self._tracker.remove(name)
        if company:
            self._searches.forget(lambda query: names(company, query))
        with self.saver.lock:
            # Changes wait in a second file first. Empty that one too.
            self._connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def begin(self, name: str) -> None:
        """Your own computer has no limits."""

    def end(self, name: str, tools: Tools | None, *, worked: bool) -> None:
        pass

    def close(self) -> None:
        self._tracker.close()
        self._searches.close()
        self._connection.close()
