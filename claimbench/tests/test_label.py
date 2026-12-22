import json
import os
import threading
from collections.abc import Iterator
from http.client import HTTPConnection
from pathlib import Path
from typing import Any

import pytest

from claims import Claims, load
from label import MAX_BODY, MAX_NOTE, Labels, LabelsError, Server

DATA = Path(__file__).parent.parent / "data"


@pytest.fixture
def claims() -> Claims:
    return load(DATA / "development.json")


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "labels" / "development.first.json"


@pytest.fixture
def server(claims: Claims, path: Path) -> Iterator[Server]:
    server = Server(0, claims, Labels(path, claims))
    thread = threading.Thread(target=server.serve_forever, args=(0.01,))
    thread.start()
    yield server
    server.shutdown()
    server.server_close()
    thread.join()


def request(
    server: Server, method: str, target: str, body: bytes = b"", **changes: str | None
) -> tuple[int, dict[str, str], bytes]:
    """Send one request. Changes replace a header, or leave it out if None."""
    host = f"127.0.0.1:{server.server_port}"
    headers: dict[str, str | None] = {"Host": host}
    if method == "POST":
        headers |= {
            "Origin": f"http://{host}",
            "Content-Type": "application/json",
            "Content-Length": str(len(body)),
        }
    headers |= {name.replace("_", "-"): value for name, value in changes.items()}
    connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    try:
        connection.putrequest(method, target, skip_host=True, skip_accept_encoding=True)
        for name, value in headers.items():
            if value is not None:
                connection.putheader(name, value)
        connection.endheaders(body or None)
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        connection.close()


def post(server: Server, content: Any, **changes: str | None) -> int:
    return request(server, "POST", "/label", json.dumps(content).encode(), **changes)[0]


def test_an_answer_is_saved_and_shown_again(server: Server, path: Path, claims: Claims) -> None:
    assert post(server, {"id": "CB-002", "label": "not_supported", "note": " odd é "}) == 200
    assert post(server, {"id": "CB-001", "label": "unsure"}) == 200
    expected = {
        "CB-001": {"label": "unsure"},
        "CB-002": {"label": "not_supported", "note": "odd é"},
    }
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved == {"split": "development", "labels": expected}
    assert list(saved["labels"]) == ["CB-001", "CB-002"]
    assert Labels(path, claims).all() == expected
    assert json.loads(request(server, "GET", "/data")[2])["labels"] == expected


def test_an_answer_can_be_changed(server: Server, path: Path) -> None:
    post(server, {"id": "CB-001", "label": "unsure", "note": "check"})
    post(server, {"id": "CB-001", "label": "supported", "note": ""})
    assert json.loads(path.read_text())["labels"] == {"CB-001": {"label": "supported"}}


def test_the_page_never_mentions_an_answer(server: Server) -> None:
    data = json.loads(request(server, "GET", "/data")[2])
    assert len(data["claims"]) == 150
    shown = {"id", "type", "text", "project", "projectUrl", "commit"}
    shown |= {"links", "search", "searchUrl"}
    assert all(set(claim) == shown for claim in data["claims"])


def test_the_page_only_runs_its_own_script(server: Server) -> None:
    status, headers, body = request(server, "GET", "/")
    assert status == 200
    policy = headers["Content-Security-Policy"]
    nonce = policy.split("script-src 'nonce-")[1].split("'")[0]
    assert "default-src 'none'" in policy
    assert f'<script nonce="{nonce}">'.encode() in body
    assert b"{{nonce}}" not in body
    assert request(server, "GET", "/")[1]["Content-Security-Policy"] != policy


@pytest.mark.parametrize("host", ["evil.example", "127.0.0.1", "", None])
def test_a_request_for_another_address_is_refused(
    server: Server, path: Path, host: str | None
) -> None:
    assert request(server, "GET", "/data", Host=host)[0] == 403
    answer = {"id": "CB-001", "label": "supported"}
    assert post(server, answer, Host=host, Origin=f"http://{host}") == 403
    assert not path.exists()


@pytest.mark.parametrize("origin", ["https://evil.example", "null", "", None])
def test_another_website_cannot_save_an_answer(
    server: Server, path: Path, origin: str | None
) -> None:
    assert post(server, {"id": "CB-001", "label": "supported"}, Origin=origin) == 403
    assert not path.exists()


@pytest.mark.parametrize(
    "content",
    [
        {"id": "CB-999", "label": "supported"},
        {"id": "CB-001", "label": "yes"},
        {"id": "CB-001", "label": ["supported"]},
        {"id": ["CB-001"], "label": "supported"},
        {"id": "CB-001"},
        {"id": "CB-001", "label": "supported", "note": "x" * (MAX_NOTE + 1)},
        {"id": "CB-001", "label": "supported", "note": 5},
        ["CB-001", "supported"],
        "CB-001",
    ],
)
def test_a_bad_answer_is_refused(server: Server, path: Path, content: Any) -> None:
    assert post(server, content) == 400
    assert not path.exists()


def test_a_bad_request_is_refused(server: Server, path: Path) -> None:
    answer = {"id": "CB-001", "label": "supported"}
    assert post(server, answer, Content_Type="text/plain") == 415
    assert post(server, answer, Content_Length=None) == 411
    assert post(server, answer, Content_Length="-1") == 411
    assert post(server, answer, Content_Length=str(MAX_BODY + 1)) == 413
    assert request(server, "POST", "/label", b"{")[0] == 400
    assert request(server, "POST", "/other", b"{}")[0] == 404
    assert request(server, "GET", "/label.py")[0] == 404
    assert not path.exists()


@pytest.mark.parametrize(
    "text",
    [
        "",
        "[]",
        '{"split": "development"}',
        '{"split": "held-out", "labels": {}}',
        '{"split": "development", "labels": {"CB-999": {"label": "supported"}}}',
        '{"split": "development", "labels": {"CB-001": {"label": "yes"}}}',
        '{"split": "development", "labels": {"CB-001": {}}}',
    ],
)
def test_labels_that_cannot_be_read_are_left_alone(claims: Claims, path: Path, text: str) -> None:
    path.parent.mkdir()
    path.write_text(text)
    with pytest.raises(LabelsError, match="cannot be used"):
        Labels(path, claims)
    assert path.read_text() == text


def test_a_failed_save_keeps_the_old_file(
    server: Server, path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    post(server, {"id": "CB-001", "label": "supported"})
    before = path.read_text()

    def fail(*_: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", fail)
    assert post(server, {"id": "CB-002", "label": "supported"}) == 500
    assert path.read_text() == before
    assert list(path.parent.iterdir()) == [path]
    assert list(server.labels.all()) == ["CB-001"]


@pytest.mark.parametrize("path", sorted((DATA.parent / "labels").glob("*.json")), ids=str)
def test_saved_labels_fit_the_claims(path: Path) -> None:
    split = path.name.split(".")[0]
    assert Labels(path, load(DATA / f"{split}.json")).all()
