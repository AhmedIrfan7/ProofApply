"""Gets this computer ready: the model's memory in Ollama, and the pages of the website."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from proofapply_verifier.chat import ChatError

CONTEXT = 16_384
"""How many tokens our questions and their answers need."""
_LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost"}
_NOT_RUNNING = "Ollama is not running. Start it, or get it from https://ollama.com"

Send = Callable[[str, dict[str, Any] | None], dict[str, Any] | None]
"""Asks Ollama for something. The answer is None if it does not know the address or the model."""


class NotReadyError(ChatError):
    """The student has to start or get something first."""


def ready_model(model: str, url: str, send: Send | None = None) -> str:
    """The name to use for ``model``, so that it reads our whole questions.

    Ollama gives a model little room by default, and cuts long questions without saying so.
    So we save the model under a second name with more room. Both names share one file.
    """
    parts = urlsplit(url)
    if parts.hostname not in _LOCAL_HOSTS or not parts.path.rstrip("/").endswith("/v1"):
        return model
    send = send or _sender(f"{parts.scheme}://{parts.netloc}")
    if "version" not in (send("/api/version", None) or {}):
        return model  # Another program, such as llama.cpp. Its owner decides about the room.
    known = send("/api/show", {"model": model})
    if known is None:
        raise NotReadyError(
            f"Ollama does not have this model yet. Get it with: ollama pull {model}"
        )
    room = re.search(r"^num_ctx\s+(\d+)", str(known.get("parameters") or ""), re.MULTILINE)
    if room and int(room[1]) >= CONTEXT:
        return model
    name = f"proofapply-{model.replace('/', '-')}"
    wanted = {"model": name, "from": model, "parameters": {"num_ctx": CONTEXT}, "stream": False}
    return name if send("/api/create", wanted) else model


def _sender(server: str) -> Send:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def send(path: str, body: dict[str, Any] | None) -> dict[str, Any] | None:
        request = urllib.request.Request(  # noqa: S310 - only this computer, see ready_model
            f"{server}{path}",
            json.dumps(body).encode() if body else None,
            {"Content-Type": "application/json"},
        )
        try:
            with opener.open(request, timeout=30) as response:
                answer = json.loads(response.read(5_000_000))
        except urllib.error.HTTPError as error:
            error.close()
            return None
        except ValueError:
            return None
        except OSError:
            raise NotReadyError(_NOT_RUNNING) from None
        return answer if isinstance(answer, dict) else None

    return send


def ready_site(web: Path, tell: Callable[[str], None]) -> None:
    """Build the pages in ``web/out`` if they are missing, or older than their code."""
    index = web / "out" / "index.html"
    if not (web / "package.json").is_file() or not _is_old(web, index):
        return
    npm = shutil.which("npm")
    if npm is None:
        if index.is_file():
            tell("The website is older than its code. Install Node.js 24 or newer to build it")
            return
        raise ValueError("Install Node.js 24 or newer from https://nodejs.org to build the website")
    tell("Building the website. This takes a minute, and only happens after a change")
    installed = web / "node_modules" / ".package-lock.json"
    if not installed.is_file() or _changed(installed) < _changed(web / "package-lock.json"):
        _run([npm, "ci", "--ignore-scripts", "--no-audit", "--no-fund"], web)
    _run([npm, "run", "build"], web)


def _is_old(web: Path, index: Path) -> bool:
    if not index.is_file():
        return True
    code = [web / "package-lock.json", web / "next.config.ts", *(web / "app").rglob("*")]
    return max(_changed(path) for path in code if path.is_file()) > _changed(index)


def _changed(path: Path) -> float:
    return path.stat().st_mtime


def _run(command: list[str], folder: Path) -> None:
    done = subprocess.run(  # noqa: S603 - fixed commands, no shell
        command,
        cwd=folder,
        env={**os.environ, "NEXT_TELEMETRY_DISABLED": "1"},
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if done.returncode:
        words = " ".join([Path(command[0]).stem, *command[1:3]])
        last = "\n".join((done.stderr or done.stdout).strip().splitlines()[-15:])
        raise ValueError(f"Could not build the website. {words} said:\n{last}")
