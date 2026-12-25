from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from proofapply_verifier.chat import Chat, ChatError
from proofapply_verifier.cli import verify

KEY = "made-up-key"


class Server(HTTPServer):
    status = 200
    body: bytes = b""
    location: str | None = None
    requests: list[tuple[str, dict[str, str], dict[str, object]]]


class Handler(BaseHTTPRequestHandler):
    server: Server

    def do_POST(self) -> None:
        size = int(self.headers["Content-Length"])
        self.server.requests.append(
            (self.path, dict(self.headers), json.loads(self.rfile.read(size)))
        )
        self.send_response(self.server.status)
        if self.server.location:
            self.send_header("Location", self.server.location)
        self.end_headers()
        self.wfile.write(self.server.body)

    do_GET = do_POST

    def log_message(self, *_: object) -> None:
        pass


@pytest.fixture
def server() -> Iterator[Server]:
    server = Server(("127.0.0.1", 0), Handler)
    server.requests = []
    thread = threading.Thread(target=server.serve_forever, args=(0.01,))
    thread.start()
    yield server
    server.shutdown()
    thread.join()
    server.server_close()


def reply(content: object, finish: str = "stop", tokens: int = 7) -> bytes:
    choice = {"message": {"content": content}, "finish_reason": finish}
    usage = {"prompt_tokens": tokens, "completion_tokens": 2}
    return json.dumps({"choices": [choice], "usage": usage}).encode()


def address(server: Server) -> str:
    return f"http://127.0.0.1:{server.server_port}/v1/"


def test_question_and_answer(server: Server) -> None:
    server.body = reply("hello")
    chat = Chat("small", {"type": "object"}, address(server), KEY)
    assert chat("Rules", "Question") == "hello"
    assert (chat.tokens_in, chat.tokens_out) == (7, 2)
    ((path, headers, body),) = server.requests
    assert path == "/v1/chat/completions"
    assert headers["Authorization"] == f"Bearer {KEY}"
    assert body["model"] == "small"
    assert [message["content"] for message in body["messages"]] == ["Rules", "Question"]
    assert KEY not in repr(chat)


def test_question_with_a_picture(server: Server) -> None:
    server.body = reply("a cat")
    picture = "data:image/png;base64,AAAA"
    assert Chat("small", {}, address(server))("Rules", "What is it?", [picture]) == "a cat"
    ((_, _, body),) = server.requests
    assert body["messages"][1]["content"] == [
        {"type": "text", "text": "What is it?"},
        {"type": "image_url", "image_url": {"url": picture}},
    ]


@pytest.mark.parametrize(
    ("status", "body", "message"),
    [
        (500, KEY.encode(), "error 500"),
        (200, b"not json", "unexpected"),
        (200, b"[]", "unexpected"),
        (200, b'{"choices": []}', "unexpected"),
        (200, reply("half", "length"), "cut off"),
        (200, reply(""), "empty"),
        (200, reply(None), "empty"),
        (200, b"x" * 2_000_001, "too long"),
    ],
)
def test_failures_are_clear_and_never_show_the_key(
    server: Server, status: int, body: bytes, message: str
) -> None:
    server.status, server.body = status, body
    with pytest.raises(ChatError, match=message) as caught:
        Chat("small", {}, address(server), KEY)("Rules", "Question")
    assert KEY not in str(caught.value)


def test_a_missing_model_or_server_is_said(server: Server) -> None:
    server.status = 404
    with pytest.raises(ChatError, match="does not have the model small"):
        Chat("small", {}, address(server))("Rules", "Question")
    with pytest.raises(ChatError, match="Is Ollama running"):
        Chat("small", {}, "http://127.0.0.1:9/v1")("Rules", "Question")


def test_longest_answer_is_sent_only_if_set(server: Server) -> None:
    for most in (None, 500):
        server.body = reply("hello")
        Chat("small", {}, address(server), most_tokens=most)("Rules", "Question")
        assert server.requests[-1][2].get("max_completion_tokens") == most


def test_question_that_was_cut_is_an_error(server: Server) -> None:
    server.body = reply("sure")
    with pytest.raises(ChatError, match="did not read the whole question"):
        Chat("small", {}, address(server))("Rules", "long question " * 100)


def test_redirect_is_refused(server: Server) -> None:
    server.status, server.location = 302, f"{address(server)}elsewhere"
    with pytest.raises(ChatError, match="error 302"):
        Chat("small", {}, address(server), KEY)("Rules", "Question")
    assert len(server.requests) == 1


@pytest.mark.parametrize(
    "url",
    ["http://api.example.com/v1", "http://127.0.0.1.example.com/v1", "file:///etc/passwd", "x"],
)
def test_unsafe_address_is_refused(url: str) -> None:
    with pytest.raises(ChatError, match="Only https"):
        Chat("small", {}, url)


def test_password_in_address_is_refused() -> None:
    with pytest.raises(ChatError, match="password"):
        Chat("small", {}, "https://user:pass@api.example.com/v1")


def test_verify_command(make_repo, server: Server, capsys: pytest.CaptureFixture[str]) -> None:
    builder = make_repo({"a.py": "def retry_request():\n    return send_again()\n"})
    evidence = [{"line": 2, "quote": "return send_again()"}]
    answer = {"explanation": "It \x1b[2J does.", "evidence": evidence, "answer": "supported"}
    server.body = reply(json.dumps(answer), tokens=900)
    command = [str(builder.folder), "Retries requests", "--model", "m", "--url", address(server)]
    assert verify(command) == 0
    text = capsys.readouterr().out
    assert "CHECK THIS YOURSELF" in text
    assert "a.py:2" in text
    assert "\x1b" not in text

    assert verify([*command, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["verdict"] == "check this yourself"

    server.status = 500
    assert verify(command) == 2
    assert "error 500" in capsys.readouterr().err
    assert verify([*command, "--uses", "Quantum"]) == 2
