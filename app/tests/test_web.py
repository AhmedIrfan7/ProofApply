import base64
import hashlib
import json
import sys
import threading
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import langsmith
import pytest
from conftest import LIMIT, POST, Script, judge
from fastapi.testclient import TestClient
from langsmith.utils import tracing_is_enabled
from proofapply_verifier.chat import ChatError
from test_application import another, script, text_of

from proofapply.flow import collect
from proofapply.graph import Tools
from proofapply.job import Job
from proofapply.ledger import Ledger
from proofapply.profile import Profile
from proofapply.search import Page, Search, SearchError
from proofapply.web import create_app

NEW = {
    "post": POST,
    "profile": {
        "name": "Sara Khan",
        "email": "sara.khan@example.com",
        "commit_emails": ["sara@example.com"],
    },
    "repositories": ["https://github.com/sara/demo"],
}


class Server:
    def __init__(
        self, database: Path, project: object, model: object, search: Search | None = None
    ) -> None:
        def look(job: Job, profile: Profile, _: object, *rest: Any) -> Ledger:
            return collect(job, profile, [project], *rest)

        self.answer = model

        def tools(tell: object) -> Tools:
            return Tools(self.answer, judge, tell, collect=look, search=search)

        self.client = TestClient(create_app(database, tools), base_url="http://127.0.0.1")

    def wait(self, name: str) -> dict[str, Any]:
        for _ in range(200):
            view: dict[str, Any] = self.client.get(f"/api/applications/{name}").json()
            if view["status"] != "working":
                return view
            time.sleep(0.05)
        raise AssertionError("The work never ended")

    def post(self, path: str, body: object = None, **options: Any) -> Any:
        return self.client.post(f"/api/applications{path}", json=body, **options)


@pytest.fixture
def server(make_project, tmp_path: Path) -> Iterator[Server]:
    model = script(LIMIT, "Raises an error for too many requests.")
    server = Server(tmp_path / "work.db", make_project(), model)
    with server.client:
        yield server


def test_application_waits_for_the_student_twice(server: Server) -> None:
    name = server.post("", NEW).json()["id"]
    view = server.wait(name)
    assert view["status"] == "confirm needs"
    assert [need["id"] for need in view["job"]["needs"]] == ["N1"]

    assert server.post(f"/{name}/needs", {"keep": ["N1"]}).status_code == 202
    view = server.wait(name)
    assert view["status"] == "review claims"
    assert view["undecided"] == ["C1", "C2"]
    assert view["claims"][0]["questions"][0].startswith("Why 10,")
    (answer,) = view["answers"]
    assert (answer["claims"], answer["skills"]) == (["C1", "C2"], ["FastAPI"])
    assert view["draft"]["email"] == ""
    assert server.client.get(f"/api/applications/{name}/files/cv.pdf").status_code == 409

    server.post(f"/{name}/claims", {"claims": {"C1": True}})
    assert server.wait(name)["undecided"] == ["C2"]
    server.post(f"/{name}/claims", {"claims": {"C2": False}})
    view = server.wait(name)
    assert (view["status"], view["undecided"]) == ("review claims", [])
    assert view["waiting_opening"] == view["draft"]["opening"]
    server.post(f"/{name}/claims", {"claims": {}, "keep_opening": True})
    view = server.wait(name)
    assert view["status"] == "ready"
    assert LIMIT in view["draft"]["email"]
    cv = server.client.get(f"/api/applications/{name}/files/cv.pdf")
    assert LIMIT in text_of(cv.content)
    assert "too many" not in text_of(cv.content)
    assert server.client.get(f"/api/applications/{name}/files/other.txt").status_code == 404


def test_wrong_requests_are_refused(server: Server) -> None:
    assert server.post("", NEW | {"post": " "}).status_code == 422
    assert server.post("", NEW | {"repositories": []}).status_code == 422
    assert server.post("", NEW | {"extra": 1}).status_code == 422
    unknown = "/00000000-0000-0000-0000-000000000000"
    assert server.client.get(f"/api/applications{unknown}").status_code == 404
    assert server.post(f"{unknown}/needs", {"keep": ["N1"]}).status_code == 404

    name = server.post("", NEW).json()["id"]
    server.wait(name)
    assert server.post(f"/{name}/needs", {"keep": []}).status_code == 422
    assert server.post(f"/{name}/claims", {"claims": {"C1": True}}).status_code == 409
    assert server.post(f"/{name}/retry").status_code == 409


def test_other_websites_cannot_use_the_server(server: Server) -> None:
    assert server.post("", NEW, headers={"origin": "https://evil.example"}).status_code == 403
    assert server.post("", NEW, headers={"host": "evil.example"}).status_code == 400
    assert server.post("", NEW, headers={"origin": "http://127.0.0.1"}).status_code == 201


class Failing(Script):
    """Fails once, as a model server does when it is not running."""

    failed = False

    def __call__(self, *question: Any) -> Any:
        if not self.failed:
            self.failed = True
            raise self.error
        return super().__call__(*question)


@pytest.mark.parametrize(
    ("error", "shown"),
    [
        (ChatError("Could not reach the model"), "Could not reach the model"),
        (RuntimeError("secret detail"), "Something went wrong on our side"),
    ],
)
def test_failed_step_can_be_tried_again(
    make_project, tmp_path: Path, error: Exception, shown: str
) -> None:
    model = Failing(*script(LIMIT).answers)
    model.error = error
    server = Server(tmp_path / "work.db", make_project(), model)
    with server.client:
        name = server.post("", NEW).json()["id"]
        view = server.wait(name)
        assert (view["status"], view["progress"]) == ("failed", shown)
        assert server.post(f"/{name}/retry").status_code == 202
        assert server.wait(name)["status"] == "confirm needs"


def test_work_survives_a_restart_and_holds_no_key(make_project, tmp_path: Path) -> None:
    project, database = make_project(), tmp_path / "work.db"
    model = script(LIMIT)
    model.key = "sk-very-secret"
    first = Server(database, project, model)
    with first.client:
        name = first.post("", NEW).json()["id"]
        first.wait(name)
    second = Server(database, project, Script(*model.answers))
    with second.client:
        assert second.wait(name)["status"] == "confirm needs"
        second.post(f"/{name}/needs", {"keep": ["N1"]})
        assert second.wait(name)["status"] == "review claims"
    saved = b"".join(path.read_bytes() for path in tmp_path.glob("work.db*"))
    assert b"sk-very-secret" not in saved
    assert json.dumps(NEW["profile"]["name"]).strip('"').encode() in saved


@pytest.mark.skipif(sys.platform == "win32", reason="Windows protects the folder of each user")
def test_saved_work_is_private(make_project, tmp_path: Path) -> None:
    database = tmp_path / "work.db"
    with Server(database, make_project(), Script()).client:
        assert database.stat().st_mode & 0o077 == 0


def test_steps_are_never_sent_to_an_outside_service(
    make_project, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Even if the student's computer has tracing switched on for another project."""
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    seen = []

    class Watching(Script):
        def __call__(self, *question: Any) -> Any:
            seen.append(tracing_is_enabled())
            return super().__call__(*question)

    langsmith.configure(enabled=None)
    assert tracing_is_enabled()
    server = Server(tmp_path / "work.db", make_project(), Watching(*script(LIMIT).answers))
    with server.client:
        server.wait(server.post("", NEW).json()["id"])
    assert seen == [False]


def test_saved_applications_are_listed_and_tracked(server: Server) -> None:
    assert server.client.get("/api/applications").json() == []
    name = server.post("", NEW).json()["id"]
    server.wait(name)
    (first,) = server.client.get("/api/applications").json()
    assert (first["id"], first["stage"], first["status"]) == (name, "draft", "confirm needs")
    assert (first["title"], first["company"]) == ("Junior AI Engineer", "Acme Labs")

    assert server.post(f"/{name}/stage", {"stage": "applied"}).status_code == 204
    assert server.client.get("/api/applications").json()[0]["stage"] == "applied"
    assert server.post(f"/{name}/stage", {"stage": "hired"}).status_code == 422
    assert server.post(f"/{uuid.uuid4()}/stage", {"stage": "applied"}).status_code == 404


def test_details_are_remembered_until_they_are_deleted(server: Server) -> None:
    assert server.client.get("/api/details").json() is None
    name = server.post("", NEW).json()["id"]
    server.wait(name)
    last = server.client.get("/api/details").json()
    assert last["repositories"] == NEW["repositories"]
    assert last["profile"]["commit_emails"] == ["sara@example.com"]
    server.client.delete(f"/api/applications/{name}")
    assert server.client.get("/api/details").json() is None


def test_deleting_leaves_nothing_behind(server: Server, tmp_path: Path) -> None:
    name = server.post("", NEW).json()["id"]
    server.wait(name)

    def saved() -> bytes:
        return b"".join(path.read_bytes() for path in tmp_path.glob("work.db*"))

    assert b"sara.khan@example.com" in saved()
    other = {"origin": "https://evil.example"}
    assert server.client.delete(f"/api/applications/{name}", headers=other).status_code == 403
    assert server.client.delete(f"/api/applications/{name}").status_code == 204
    assert server.client.get(f"/api/applications/{name}").status_code == 404
    assert server.client.get("/api/applications").json() == []
    assert server.client.delete(f"/api/applications/{name}").status_code == 404
    assert b"sara.khan@example.com" not in saved()
    assert b"LangGraph" not in saved()


def test_running_work_cannot_be_deleted(make_project, tmp_path: Path) -> None:
    go = threading.Event()

    class Waiting(Script):
        def __call__(self, *question: Any) -> Any:
            go.wait(10)
            return super().__call__(*question)

    server = Server(tmp_path / "work.db", make_project(), Waiting(*script(LIMIT).answers))
    with server.client:
        name = server.post("", NEW).json()["id"]
        assert server.client.delete(f"/api/applications/{name}").status_code == 409
        go.set()
        assert server.wait(name)["status"] == "confirm needs"


def test_answers_do_not_wait_for_other_applications(server: Server) -> None:
    """The student once had to wait minutes for a step that takes no time."""
    name = server.post("", NEW).json()["id"]
    server.wait(name)
    server.post(f"/{name}/needs", {"keep": ["N1"]})
    assert server.wait(name)["status"] == "review claims"

    go, model = threading.Event(), server.answer

    def slow(*question: Any, **options: Any) -> Any:
        go.wait(10)
        return model(*question, **options)

    server.answer = slow
    others = [server.post("", NEW).json()["id"] for _ in range(3)]
    try:
        body = {"claims": {"C1": True, "C2": False}, "keep_opening": False}
        assert server.post(f"/{name}/claims", body).status_code == 202
        assert server.client.get(f"/api/applications/{name}").json()["status"] == "ready"
        progress = [
            server.client.get(f"/api/applications/{other}").json()["progress"] for other in others
        ]
        assert progress[1:] == [
            "Waiting for its turn, after 1 other",
            "Waiting for its turn, after 2 others",
        ]
        server.client.delete(f"/api/applications/{name}")
    finally:
        go.set()


def test_waiting_work_survives_a_stop(make_project, tmp_path: Path) -> None:
    go, project, database = threading.Event(), make_project(), tmp_path / "work.db"

    class Waiting(Script):
        def __call__(self, *question: Any) -> Any:
            go.wait(10)
            return super().__call__(*question)

    first = Server(database, project, Waiting(*script(LIMIT).answers))
    with first.client:
        names = [first.post("", NEW).json()["id"] for _ in range(2)]
        threading.Timer(0.2, go.set).start()  # The second one never gets its turn.
    second = Server(database, project, script(LIMIT))
    with second.client:
        shown = {
            item["id"]: item["status"] for item in second.client.get("/api/applications").json()
        }
        assert shown == {names[0]: "confirm needs", names[1]: "failed"}
        assert second.post(f"/{names[1]}/retry").status_code == 202
        assert second.wait(names[1])["status"] == "confirm needs"


def test_only_our_own_scripts_may_run(make_project, tmp_path: Path) -> None:
    site = tmp_path / "site"
    (site / "privacy").mkdir(parents=True)
    (site / "index.html").write_text('<script src="/a.js"></script><script id="x">one()</script>')
    (site / "privacy" / "index.html").write_text("<script>two()</script>")
    client = TestClient(
        create_app(tmp_path / "work.db", lambda tell: Tools(script(), judge, tell), site),
        base_url="http://127.0.0.1",
    )
    with client:
        policy = client.get("/privacy/").headers["content-security-policy"]
    rule = next(part for part in policy.split("; ") if part.startswith("script-src"))
    hashes = [
        base64.b64encode(hashlib.sha256(text).digest()).decode() for text in (b"one()", b"two()")
    ]
    assert rule == "script-src 'self' " + " ".join(sorted(f"'sha256-{item}'" for item in hashes))


NEWS = Page(
    url="https://acme.example/news",
    title="Acme Labs news",
    text="Acme Labs now helps forty hospitals plan their night shifts.",
)
FOUND = {
    "same_company": [1, 2],
    "facts": [
        {
            "fact": "Acme Labs helps hospitals plan night shifts.",
            "quote": "helps forty hospitals plan their night shifts",
            "source": 2,
        }
    ],
    "searches": ["Acme Labs hospitals"],
    "finished": False,
}


def test_company_is_researched_and_forgotten_again(make_project, tmp_path: Path) -> None:
    model = script(LIMIT)
    model.answers += [FOUND, FOUND | {"finished": True}]
    asked: list[str] = []

    def search(query: str) -> list[Page]:
        asked.append(query)
        return [NEWS]

    server = Server(tmp_path / "work.db", make_project(), model, search)
    with server.client:
        name = server.post("", NEW).json()["id"]
        server.wait(name)
        server.post(f"/{name}/needs", {"keep": ["N1"]})
        view = server.wait(name)
        assert [fact["link"] for fact in view["company"]["facts"]] == [NEWS.url]
        assert view["draft"]["opening"]
        assert view["draft"]["email"] == ""
        assert asked == ["acme labs hospitals"]
        assert not any("sara" in message for message in model.messages if "Source 1" in message)

        server.client.request("DELETE", f"/api/applications/{name}", json={})
        saved = b"".join(path.read_bytes() for path in tmp_path.glob("work.db*"))
        assert b"night shifts" not in saved
        assert b"acme labs hospitals" not in saved


@pytest.mark.parametrize("keep", [True, False])
def test_student_decides_about_the_opening(server: Server, keep: bool) -> None:
    name = server.post("", NEW).json()["id"]
    server.wait(name)
    server.post(f"/{name}/needs", {"keep": ["N1"]})
    opening = server.wait(name)["draft"]["opening"]
    assert opening
    server.post(f"/{name}/claims", {"claims": {"C1": True, "C2": True}, "keep_opening": keep})
    assert (opening in server.wait(name)["draft"]["email"]) is keep


def test_another_version_after_the_first_is_ready(make_project, tmp_path: Path) -> None:
    opening = "I am interested in how Acme Labs serves its users."
    model = script(LIMIT, "Raises an error for too many requests.")
    server = Server(tmp_path / "work.db", make_project(), model)
    with server.client:
        name = server.post("", NEW).json()["id"]
        assert server.wait(name)["can_rewrite"] is False
        assert server.post(f"/{name}/rewrite", {"wish": ""}).status_code == 409
        server.post(f"/{name}/needs", {"keep": ["N1"]})
        server.wait(name)
        decisions = {"claims": {"C1": True, "C2": False}, "keep_opening": True}
        server.post(f"/{name}/claims", decisions)
        view = server.wait(name)
        assert (view["status"], view["can_rewrite"], view["rewrites_left"]) == ("ready", True, None)

        assert server.post(f"/{name}/rewrite", {"wish": "x" * 301}).status_code == 422
        model.answers.append(another(opening, "C1", "C2"))
        assert server.post(f"/{name}/rewrite", {"wish": "Shorter"}).status_code == 202
        view = server.wait(name)
        assert (view["status"], view["undecided"]) == ("review claims", [])
        assert view["waiting_opening"] == opening
        # Nothing can be downloaded until the student has seen the new sentence.
        assert server.client.get(f"/api/applications/{name}/files/email.txt").status_code == 409
        server.post(f"/{name}/claims", {"claims": {}, "keep_opening": True})
        view = server.wait(name)
        assert view["status"] == "ready"
        assert opening in view["draft"]["email"]
        assert "too many" not in view["draft"]["email"]


def test_student_adds_a_claim_that_the_draft_leaves_out(make_project, tmp_path: Path) -> None:
    opening = "I like how Acme Labs builds agents that people can trust."
    model = script(LIMIT, "Raises an error for too many requests.")
    server = Server(tmp_path / "work.db", make_project(), model)
    with server.client:
        name = server.post("", NEW).json()["id"]
        server.wait(name)
        server.post(f"/{name}/needs", {"keep": ["N1"]})
        assert server.wait(name)["spare"] == []
        model.answers.append(another(opening, "C1"))
        server.post(f"/{name}/rewrite", {"wish": ""})
        view = server.wait(name)
        assert [claim["id"] for claim in view["claims"]] == ["C1"]
        (spare,) = view["spare"]
        assert spare["id"] == "C2"
        assert spare["passages"] and spare["questions"]

        assert server.post(f"/{name}/claims", {"claims": {"C9": True}}).status_code == 422
        decisions = {"claims": {"C1": True, "C2": True}, "keep_opening": True}
        assert server.post(f"/{name}/claims", decisions).status_code == 202
        view = server.wait(name)
        assert (view["status"], view["spare"]) == ("ready", [])
        cv = server.client.get(f"/api/applications/{name}/files/cv.pdf")
        assert "too many requests" in text_of(cv.content)


def test_a_failed_rewrite_keeps_the_last_version(make_project, tmp_path: Path) -> None:
    model = script(LIMIT)
    server = Server(tmp_path / "work.db", make_project(), model)
    with server.client:
        name = server.post("", NEW).json()["id"]
        server.wait(name)
        server.post(f"/{name}/needs", {"keep": ["N1"]})
        server.wait(name)
        server.post(f"/{name}/claims", {"claims": {"C1": True}, "keep_opening": True})
        ready = server.wait(name)

        def broken(*_: object) -> Any:
            raise ChatError("Could not reach the model")

        server.answer = broken
        server.post(f"/{name}/rewrite", {"wish": ""})
        view = server.wait(name)
        assert (view["status"], view["draft"]) == ("ready", ready["draft"])
        assert view["progress"] == ("We could not write another version. Could not reach the model")


def test_broken_search_does_not_stop_the_application(make_project, tmp_path: Path) -> None:
    def broken(_: str) -> list[Page]:
        raise SearchError("The web search is busy")

    model = script(LIMIT)
    model.answers.append(FOUND)
    server = Server(tmp_path / "work.db", make_project(), model, broken)
    with server.client:
        name = server.post("", NEW).json()["id"]
        server.wait(name)
        server.post(f"/{name}/needs", {"keep": ["N1"]})
        view = server.wait(name)
        assert view["status"] == "review claims"
        assert view["company"]["note"].startswith("The web search is busy")


def test_screenshots_give_text_for_the_student_to_check(make_project, tmp_path: Path) -> None:
    model = Script({"lines": ["AI Engineer", "Build APIs with FastAPI"]})
    with Server(tmp_path / "work.db", make_project(), model).client as client:
        picture = base64.b64encode(b"\x89PNG\r\n\x1a\n").decode()
        reply = client.post("/api/screenshots", json={"pictures": [picture]})
        assert reply.json() == {"post": "AI Engineer\nBuild APIs with FastAPI"}
        assert client.get("/api/applications").json() == []
        for bad in ([], ["not a picture"], [picture] * 9):
            assert client.post("/api/screenshots", json={"pictures": bad}).status_code == 422


def test_unreachable_model_is_no_crash(make_project, tmp_path: Path) -> None:
    def broken(*_: object) -> None:
        raise ChatError("Could not reach the model")

    with Server(tmp_path / "work.db", make_project(), broken).client as client:
        picture = base64.b64encode(b"\x89PNG\r\n\x1a\n").decode()
        reply = client.post("/api/screenshots", json={"pictures": [picture]})
        assert (reply.status_code, reply.json()["detail"]) == (502, "Could not reach the model")
