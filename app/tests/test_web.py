import json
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
from test_application import script, text_of

from proofapply.application import Application
from proofapply.flow import collect
from proofapply.graph import Tools
from proofapply.job import Job
from proofapply.profile import Profile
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
    def __init__(self, database: Path, project: object, model: object) -> None:
        def gather(job: Job, profile: Profile, _: object, *rest: Any) -> Application:
            return collect(job, profile, [project], *rest)

        def tools(tell: object) -> Tools:
            return Tools(model, judge, tell, gather=gather)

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
    assert view["draft"]["email"] == ""
    assert server.client.get(f"/api/applications/{name}/files/cv.pdf").status_code == 409

    server.post(f"/{name}/claims", {"claims": {"C1": True}})
    assert server.wait(name)["undecided"] == ["C2"]
    server.post(f"/{name}/claims", {"claims": {"C2": False}})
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
