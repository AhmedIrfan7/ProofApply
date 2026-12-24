import json
from pathlib import Path
from typing import Any

import pytest

from proofapply.search import Page, SavedSearches, SearchError, Tavily

GOOD = {
    "url": "https://acme.example/",
    "title": "Acme\n Labs",
    "content": "Makes  things.",
    "published_date": "Tue, 11 Mar 2025 17:00:00 GMT",
}


class Offline(Tavily):
    reply: Any = None

    def _send(self, request: Any) -> Any:
        self.sent = request
        return self.reply


def test_results_become_pages() -> None:
    search = Offline("tvly-secret")
    unsafe = GOOD | {"url": "javascript:alert(1)"}
    search.reply = {"results": [GOOD, unsafe, {"url": None}, GOOD | {"published_date": "?"}]}
    pages = search("acme labs")
    assert pages[0] == Page(
        url="https://acme.example/", title="Acme Labs", text="Makes things.", date="2025-03-11"
    )
    assert [page.date for page in pages] == ["2025-03-11", None]
    assert json.loads(search.sent.data)["search_depth"] == "basic"
    assert "tvly-secret" not in search.sent.full_url + search.sent.data.decode() + repr(search)


@pytest.mark.parametrize("reply", [None, [], {}, {"results": "no"}])
def test_strange_answers_are_refused(reply: Any) -> None:
    search = Offline("x")
    search.reply = reply
    with pytest.raises(SearchError):
        search("acme")


def test_same_search_is_only_paid_once(tmp_path: Path) -> None:
    asked: list[str] = []

    def web(query: str) -> list[Page]:
        asked.append(query)
        return [Page(url="https://acme.example/", title="", text=query)]

    saved = SavedSearches(tmp_path / "work.db")
    first = saved.through(web)("Acme  Labs")
    assert saved.through(web)("acme labs") == first
    assert asked == ["acme labs"]
    saved.forget(lambda query: "acme" in query)
    saved.through(web)("acme labs")
    assert len(asked) == 2
    saved.close()
