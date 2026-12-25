import json
import os
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from proofapply import cli, local
from proofapply.local import CONTEXT, NotReadyError, ready_model, ready_site


class Ollama(BaseHTTPRequestHandler):
    """Knows one model, and forgets most of a long question like the real one."""

    room = 0
    is_ollama = True
    can_copy = True
    made: list[dict[str, Any]]

    def _reply(self, status: int, content: object) -> None:
        self.send_response(status)
        self.end_headers()
        self.wfile.write(json.dumps(content).encode())

    def do_GET(self) -> None:
        self._reply(*((200, {"version": "1"}) if self.is_ollama else (404, {})))

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/create":
            self.made.append(body)
            self._reply(200 if self.can_copy else 500, {"status": "success"})
        elif body == {"model": "team/small:4b"}:
            extra = f"num_ctx                        {self.room}\n" if self.room else ""
            self._reply(200, {"parameters": f"{extra}temperature                    1"})
        else:
            self._reply(404, {"error": "not found"})

    def log_message(self, *_: object) -> None:
        pass


@pytest.fixture
def ollama() -> Iterator[tuple[type[Ollama], str]]:
    kind = type("Kind", (Ollama,), {"made": []})
    server = HTTPServer(("127.0.0.1", 0), kind)
    thread = threading.Thread(target=server.serve_forever, args=(0.01,))
    thread.start()
    yield kind, f"http://127.0.0.1:{server.server_port}/v1"
    server.shutdown()
    thread.join()
    server.server_close()


def test_model_gets_room_for_whole_questions(ollama) -> None:
    kind, url = ollama
    assert ready_model("team/small:4b", url) == "proofapply-team-small:4b"
    assert kind.made == [
        {
            "model": "proofapply-team-small:4b",
            "from": "team/small:4b",
            "parameters": {"num_ctx": CONTEXT},
            "stream": False,
        }
    ]


@pytest.mark.parametrize(
    ("change", "copies"),
    [({"room": CONTEXT}, 0), ({"is_ollama": False}, 0), ({"can_copy": False}, 1)],
)
def test_model_keeps_its_name_when_we_cannot_help(ollama, change, copies: int) -> None:
    kind, url = ollama
    for name, value in change.items():
        setattr(kind, name, value)
    assert ready_model("team/small:4b", url) == "team/small:4b"
    assert len(kind.made) == copies


def test_a_model_with_little_room_gets_more(ollama) -> None:
    kind, url = ollama
    kind.room = 4096
    assert ready_model("team/small:4b", url).startswith("proofapply-")


def test_other_services_are_never_asked() -> None:
    def send(*_: object) -> None:
        raise AssertionError

    for url in ("https://api.example/v1", "http://127.0.0.1:1/other", "http://localhost.evil/v1"):
        assert ready_model("a", url, send) == "a"


def test_what_is_missing_is_said(ollama) -> None:
    _, url = ollama
    with pytest.raises(NotReadyError, match="ollama pull big"):
        ready_model("big", url)
    with pytest.raises(NotReadyError, match="Ollama is not running"):
        ready_model("big", "http://127.0.0.1:9/v1")


def test_steps_without_a_model_work_when_ollama_is_off() -> None:
    options = cli._parser().parse_args(["serve", "--url", "http://127.0.0.1:9/v1", "--model", "a"])
    ask, judge = cli._models(options, must_be_ready=False)
    assert (ask.model, judge.model) == ("a", "a")
    with pytest.raises(NotReadyError):
        cli._models(options)


def test_a_paid_service_needs_the_name_of_a_model() -> None:
    options = cli._parser().parse_args(["serve", "--url", "https://api.example/v1"])
    with pytest.raises(ValueError, match="--model"):
        cli._models(options)


# The website


@pytest.fixture
def web(tmp_path: Path) -> Path:
    for name in ("package.json", "package-lock.json", "next.config.ts", "app/page.tsx"):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text("x", encoding="utf-8")
        os.utime(tmp_path / name, (100, 100))
    return tmp_path


@pytest.fixture
def commands(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """What npm is asked to do. It creates the same files as the real one."""
    asked: list[str] = []

    def run(command: list[str], folder: Path) -> None:
        asked.append(" ".join(command[:3]))
        made = "node_modules/.package-lock.json" if command[1] == "ci" else "out/index.html"
        (folder / made).parent.mkdir(exist_ok=True)
        (folder / made).write_text("x", encoding="utf-8")
        os.utime(folder / made, (200, 200))

    monkeypatch.setattr(local, "_run", run)
    monkeypatch.setattr(local.shutil, "which", lambda name: name)
    return asked


def test_website_is_built_once_and_after_a_change(web: Path, commands: list[str]) -> None:
    ready_site(web, lambda _: None)
    assert commands == ["npm ci --ignore-scripts", "npm run build"]
    ready_site(web, lambda _: None)
    assert len(commands) == 2
    os.utime(web / "app" / "page.tsx", (300, 300))
    ready_site(web, lambda _: None)
    assert commands[2:] == ["npm run build"]


def test_an_old_website_is_used_when_node_is_missing(
    web: Path, commands: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(local.shutil, "which", lambda _: None)
    with pytest.raises(ValueError, match=r"Install Node\.js"):
        ready_site(web, lambda _: None)
    (web / "out").mkdir()
    (web / "out" / "index.html").write_text("x", encoding="utf-8")
    os.utime(web / "out" / "index.html", (50, 50))
    said: list[str] = []
    ready_site(web, said.append)
    assert "older than its code" in said[0]
    assert commands == []


def test_a_failed_build_shows_why(web: Path) -> None:
    code = "import sys; print('page.tsx is wrong', file=sys.stderr); sys.exit(1)"
    with pytest.raises(ValueError, match=r"page\.tsx is wrong"):
        local._run([sys.executable, "-c", code], web)


def test_an_installed_app_builds_nothing(tmp_path: Path, commands: list[str]) -> None:
    ready_site(tmp_path, lambda _: None)
    assert commands == []
