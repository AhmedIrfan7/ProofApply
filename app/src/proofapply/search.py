"""Searches the public web through Tavily. It only ever sends the words of the search."""

from __future__ import annotations

import http.client
import json
import threading
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, TypeAdapter

from .tracker import connect

_ADDRESS = "https://api.tavily.com/search"
_MAX_QUERY = 200
_MAX_REPLY = 2_000_000
_MAX_PAGES = 5
_MAX_TEXT = 1_800
_KEEP = timedelta(days=30)


class SearchError(RuntimeError):
    """The web could not be searched. The application goes on without it."""


class Page(BaseModel):
    model_config = ConfigDict(frozen=True)

    url: str
    title: str
    text: str
    date: str | None = None
    """When it was published or last changed, if the search service knows."""


Search = Callable[[str], list[Page]]
_PAGES = TypeAdapter(list[Page])


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """A redirect could send the key to another website."""

    def redirect_request(self, *_: object) -> None:
        return None


@dataclass
class Tavily:
    key: str = field(repr=False)
    timeout_seconds: int = 30

    def __call__(self, query: str) -> list[Page]:
        body = {
            "query": query[:_MAX_QUERY],
            "search_depth": "basic",  # One credit. "advanced" costs two.
            "max_results": _MAX_PAGES,
            "include_published_date": True,
        }
        request = urllib.request.Request(
            _ADDRESS,
            json.dumps(body).encode(),
            {
                "Authorization": f"Bearer {self.key}",
                "Content-Type": "application/json",
                "User-Agent": "proofapply",
            },
        )
        return _pages(self._send(request))

    def _send(self, request: urllib.request.Request) -> Any:
        opener = urllib.request.build_opener(_NoRedirects())
        try:
            with opener.open(request, timeout=self.timeout_seconds) as response:
                return json.loads(response.read(_MAX_REPLY))
        except urllib.error.HTTPError as error:
            raise SearchError(_why(error.code)) from None
        except (OSError, http.client.HTTPException, ValueError):
            raise SearchError("The web search could not be reached") from None


def _why(status: int) -> str:
    if status == 401:
        return "The key for the web search is wrong"
    if status in (432, 433):
        return "The web searches for this month are used up"
    if status == 429:
        return "The web search is busy"
    return f"The web search failed with status {status}"


def _pages(reply: Any) -> list[Page]:
    results = reply.get("results") if isinstance(reply, dict) else None
    if not isinstance(results, list):
        raise SearchError("The web search gave an answer we do not understand")
    pages = []
    for result in results[:_MAX_PAGES]:
        url, title, text = (result.get(name) for name in ("url", "title", "content"))
        if isinstance(url, str) and url.startswith("https://") and isinstance(text, str):
            pages.append(
                Page(
                    url=url,
                    title=" ".join(str(title or "").split())[:200],
                    text=" ".join(text.split())[:_MAX_TEXT],
                    date=_date(result.get("published_date")),
                )
            )
    return pages


def _date(text: object) -> str | None:
    if not isinstance(text, str):
        return None
    for read in (parsedate_to_datetime, datetime.fromisoformat):
        try:
            return read(text).date().isoformat()
        except ValueError:
            continue
    return None


class SavedSearches:
    """Remembers results for a month, so that nobody pays twice for the same search."""

    def __init__(self, database: Path) -> None:
        self._connection = connect(database)
        self._lock = threading.Lock()
        with self._lock, self._connection as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS searches"
                " (query TEXT PRIMARY KEY, saved TEXT NOT NULL, pages TEXT NOT NULL)"
            )

    def close(self) -> None:
        self._connection.close()

    def through(self, search: Search) -> Search:
        """The same search, but the web is only asked when we have no fresh answer."""

        def find(query: str) -> list[Page]:
            query = " ".join(query.casefold().split())
            if (known := self._read(query)) is not None:
                return known
            pages = search(query)
            self._write(query, pages)
            return pages

        return find

    def forget(self, matches: Callable[[str], bool]) -> None:
        """Remove searches that would still tell what a deleted application was about."""
        with self._lock, self._connection as connection:
            queries = [row[0] for row in connection.execute("SELECT query FROM searches")]
            gone = [(query,) for query in queries if matches(query)]
            connection.executemany("DELETE FROM searches WHERE query = ?", gone)

    def _read(self, query: str) -> list[Page] | None:
        oldest = (datetime.now(UTC) - _KEEP).isoformat()
        with self._lock, self._connection as connection:
            connection.execute("DELETE FROM searches WHERE saved < ?", (oldest,))
            row = connection.execute(
                "SELECT pages FROM searches WHERE query = ?", (query,)
            ).fetchone()
        return _PAGES.validate_json(row[0]) if row else None

    def _write(self, query: str, pages: Sequence[Page]) -> None:
        text = _PAGES.dump_json(list(pages)).decode()
        with self._lock, self._connection as connection:
            connection.execute(
                "INSERT OR REPLACE INTO searches VALUES (?, ?, ?)",
                (query, datetime.now(UTC).isoformat(), text),
            )
