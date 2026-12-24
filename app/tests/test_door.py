"""The first thing every request meets."""

import asyncio
from collections.abc import Iterator

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from proofapply import door
from proofapply.door import Door


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(door, "_MOST", 10)
    monkeypatch.setattr(door, "_MOST_PICTURES", 20)
    app = FastAPI()

    @app.post("/{path:path}")
    async def size(request: Request) -> int:
        return len(await request.body())

    app.add_middleware(Door)
    return TestClient(app)


def in_parts(size: int) -> Iterator[bytes]:
    """Sent without saying how long it will be."""
    yield from (b"x" for _ in range(size))


@pytest.mark.parametrize(
    ("path", "size", "status"),
    [
        ("/a", 10, 200),
        ("/a", 11, 413),
        ("/api/screenshots", 20, 200),
        ("/api/screenshots", 21, 413),
    ],
)
def test_large_requests_are_turned_away(client: TestClient, path: str, size: int, status: int):
    assert client.post(path, content=b"x" * size).status_code == status
    assert client.post(path, content=in_parts(size)).status_code == status


def test_a_length_that_is_no_number_is_turned_away(client: TestClient) -> None:
    assert client.post("/a", headers={"content-length": "-1"}).status_code == 413


def test_a_wrong_length_does_not_help(client: TestClient) -> None:
    """The bytes that arrive are counted, whatever the request says about itself."""
    sent = []

    async def ask() -> None:
        async def receive() -> dict[str, object]:
            return {"type": "http.request", "body": b"x" * 50, "more_body": False}

        async def send(message: dict[str, object]) -> None:
            sent.append(message)

        scope = {
            "type": "http", "method": "POST", "path": "/a", "raw_path": b"/a", "query_string": b"",
            "root_path": "", "scheme": "http", "server": ("test", 80), "client": ("test", 1),
            "http_version": "1.1", "headers": [(b"content-length", b"5")],
        }  # fmt: skip
        await client.app(scope, receive, send)

    asyncio.run(ask())
    assert sent[0]["status"] == 413


def test_the_host_can_ask_whether_we_are_alive(client: TestClient) -> None:
    answer = client.get("/healthz", headers={"host": "10.0.0.1"})
    assert (answer.status_code, answer.json()) == (200, {"status": "ok"})
