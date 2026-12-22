"""A page on this computer for labelling the claims, one at a time.

Run it with: python3 label.py
"""

import argparse
import json
import os
import re
import secrets
import sys
import tempfile
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from claims import Claims, ClaimsError, load

HERE = Path(__file__).resolve().parent
LABELS = ("supported", "docs_only", "not_supported", "unsure")
MAX_NOTE = 500
MAX_BODY = 10_000

_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,30}")


class LabelsError(Exception):
    """The labels file cannot be used, or a label is not allowed."""


class Labels:
    """One person's labels, written to disk after every change."""

    def __init__(self, path: Path, claims: Claims) -> None:
        self._path = path
        self._split = claims.split
        self._ids = {claim.id for claim in claims.claims}
        self._lock = threading.Lock()
        self._labels = self._read()

    def _read(self) -> dict[str, dict[str, str]]:
        if not self._path.exists():
            return {}
        # Stop on anything unexpected. Starting empty would overwrite real work.
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if raw["split"] != self._split:
                raise ValueError(f"these labels are for {raw['split']!r}")
            labels = {name: dict(entry) for name, entry in raw["labels"].items()}
            for name, entry in labels.items():
                self._check(name, entry["label"], entry.get("note", ""))
        except (OSError, ValueError, KeyError, TypeError, AttributeError, LabelsError) as error:
            raise LabelsError(f"{self._path} cannot be used: {error!r}") from error
        return labels

    def _check(self, claim_id: Any, label: Any, note: Any) -> None:
        if not isinstance(claim_id, str) or claim_id not in self._ids:
            raise LabelsError("unknown claim")
        if label not in LABELS:
            raise LabelsError("unknown label")
        if not isinstance(note, str) or len(note) > MAX_NOTE:
            raise LabelsError(f"a note can have at most {MAX_NOTE} characters")

    def all(self) -> dict[str, dict[str, str]]:
        with self._lock:
            return {name: dict(entry) for name, entry in self._labels.items()}

    def set(self, claim_id: Any, label: Any, note: Any) -> None:
        self._check(claim_id, label, note)
        entry = {"label": label}
        if note.strip():
            entry["note"] = note.strip()
        with self._lock:
            changed = {**self._labels, claim_id: entry}
            self._write(changed)
            self._labels = changed

    def _write(self, labels: dict[str, dict[str, str]]) -> None:
        """Replace the file in one step, so a crash cannot leave half of it."""
        text = json.dumps(
            {"split": self._split, "labels": dict(sorted(labels.items()))},
            indent=2,
            ensure_ascii=False,
        )
        self._path.parent.mkdir(parents=True, exist_ok=True)
        handle, name = tempfile.mkstemp(dir=self._path.parent, suffix=".tmp")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                file.write(text + "\n")
                file.flush()
                os.fsync(file.fileno())
            Path(name).chmod(0o644)
            os.replace(name, self._path)
        except BaseException:
            Path(name).unlink(missing_ok=True)
            raise


def page_data(claims: Claims, labels: Labels) -> dict[str, Any]:
    return {
        "labels": labels.all(),
        "claims": [
            {
                "id": claim.id,
                "type": claim.type,
                "text": claim.text,
                "project": claim.project.repository,
                "projectUrl": claim.project.url,
                "commit": claim.project.commit[:7],
                "links": claim.links(),
                "search": claim.search,
                "searchUrl": claim.search_link(),
            }
            for claim in claims.claims
        ],
    }


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port: int, claims: Claims, labels: Labels) -> None:
        super().__init__(("127.0.0.1", port), Handler)
        self.claims = claims
        self.labels = labels
        self.page = (HERE / "page.html").read_text(encoding="utf-8")
        # Another website can point its own name at this computer, so only
        # requests that really name this address are answered.
        self.hosts = {f"127.0.0.1:{self.server_port}", f"localhost:{self.server_port}"}

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_port}/"


class Handler(BaseHTTPRequestHandler):
    server: Server
    timeout = 30

    def do_GET(self) -> None:
        if not self._host_allowed():
            self._refuse(HTTPStatus.FORBIDDEN, "wrong address")
        elif self.path == "/":
            nonce = secrets.token_urlsafe(16)
            page = self.server.page.replace("{{nonce}}", nonce)
            self._send(HTTPStatus.OK, "text/html; charset=utf-8", page.encode(), nonce)
        elif self.path == "/data":
            self._json(HTTPStatus.OK, page_data(self.server.claims, self.server.labels))
        else:
            self._refuse(HTTPStatus.NOT_FOUND, "not found")

    def do_POST(self) -> None:
        # The rest of a refused request is never read, so the connection must end.
        self.close_connection = True
        origin = self.headers.get("Origin", "")
        if not self._host_allowed() or origin != f"http://{self.headers['Host']}":
            self._refuse(HTTPStatus.FORBIDDEN, "wrong address")
            return
        if self.path != "/label":
            self._refuse(HTTPStatus.NOT_FOUND, "not found")
            return
        if self.headers.get_content_type() != "application/json":
            self._refuse(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "must be JSON")
            return
        length = self.headers.get("Content-Length", "")
        if not length.isascii() or not length.isdigit():
            self._refuse(HTTPStatus.LENGTH_REQUIRED, "length missing")
            return
        if int(length) > MAX_BODY:
            self._refuse(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "too large")
            return
        try:
            body = json.loads(self.rfile.read(int(length)))
            self.server.labels.set(body["id"], body["label"], body.get("note", ""))
        except (ValueError, KeyError, TypeError, AttributeError, LabelsError) as error:
            self._refuse(HTTPStatus.BAD_REQUEST, str(error))
        except OSError as error:
            self._refuse(HTTPStatus.INTERNAL_SERVER_ERROR, f"could not save: {error}")
        else:
            self._json(HTTPStatus.OK, {"saved": True})

    def _host_allowed(self) -> bool:
        return self.headers.get("Host", "") in self.server.hosts

    def _refuse(self, status: HTTPStatus, reason: str) -> None:
        self._json(status, {"error": reason})

    def _json(self, status: HTTPStatus, content: dict[str, Any]) -> None:
        self._send(status, "application/json", json.dumps(content).encode())

    def _send(self, status: HTTPStatus, kind: str, body: bytes, nonce: str = "") -> None:
        policy = "default-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
        if nonce:
            policy += f"; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'"
            policy += "; connect-src 'self'; img-src data:"
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Security-Policy", policy)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        """Keep the terminal quiet."""


def main() -> int:
    parser = argparse.ArgumentParser(description="Label the ClaimBench claims in your browser.")
    parser.add_argument("--name", default="first", help="whose labels these are, such as second")
    parser.add_argument("--split", default="development", help="which claims to label")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true", help="do not open the page")
    options = parser.parse_args()
    if not _NAME.fullmatch(options.name) or not _NAME.fullmatch(options.split):
        parser.error("use only small letters, digits and hyphens in names")

    path = HERE / "labels" / f"{options.split}.{options.name}.json"
    try:
        claims = load(HERE / "data" / f"{options.split}.json")
        server = Server(options.port, claims, Labels(path, claims))
    except (ClaimsError, LabelsError) as error:
        print(error, file=sys.stderr)
        return 1
    except OSError as error:
        print(f"Port {options.port}: {error}. Try --port 8766.", file=sys.stderr)
        return 1

    print(f"Labelling page: {server.url}")
    print(f"Labels are saved in {path}")
    print("Press Ctrl+C to stop. You can carry on later.")
    if not options.no_browser:
        webbrowser.open(server.url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped. Your labels are saved.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
