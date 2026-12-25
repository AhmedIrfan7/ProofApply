"""Talks to an AI model over the common "chat completions" web format.

Ollama on your own computer understands it, and so do many paid services. The rest of
the verifier never imports this file. It only needs a function that returns a reply.
"""

from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.request
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

LOCAL = "http://127.0.0.1:11434/v1"
_LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost"}
_MAX_REPLY_BYTES = 2_000_000
_MOST_CHARACTERS_PER_TOKEN = 6


class ChatError(RuntimeError):
    """The model could not be reached or gave no usable reply."""


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """A redirect could send the key and the code to another website."""

    def redirect_request(self, *_: object) -> None:
        return None


@dataclass
class Chat:
    model: str
    schema: dict[str, Any]
    url: str = LOCAL
    key: str | None = field(default=None, repr=False)
    timeout_seconds: int = 180
    most_tokens: int | None = None
    """The longest answer to pay for. Thinking counts as well."""
    effort: str | None = None
    """How long the model may think before it answers, such as "none" or "low"."""
    tokens_in: int = field(default=0, init=False)
    tokens_out: int = field(default=0, init=False)

    def __post_init__(self) -> None:
        parts = urlsplit(self.url)
        self.is_local = parts.hostname in _LOCAL_HOSTS
        if parts.scheme != "https" and not (parts.scheme == "http" and self.is_local):
            raise ChatError("Only https addresses are allowed, except on this computer")
        if parts.username or parts.password:
            raise ChatError("Do not put a password in the address")

    def _open(self, request: urllib.request.Request) -> Any:
        """Made for each question, because it cannot be sent to another process."""
        handlers: list[urllib.request.BaseHandler] = [_NoRedirects()]
        if self.is_local:
            handlers.append(urllib.request.ProxyHandler({}))
        return urllib.request.build_opener(*handlers).open(request, timeout=self.timeout_seconds)

    def __call__(self, instructions: str, message: str, pictures: Sequence[str] = ()) -> str:
        """``pictures`` are data addresses, such as ``data:image/png;base64,...``."""
        question: str | list[dict[str, Any]] = message
        if pictures:
            question = [{"type": "text", "text": message}]
            question += [{"type": "image_url", "image_url": {"url": item}} for item in pictures]
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": question},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "answer", "strict": True, "schema": self.schema},
            },
        }
        if self.is_local:
            # The same question should get the same answer. Paid services may refuse these.
            body |= {"temperature": 0, "seed": 1}
        if self.effort:
            body["reasoning_effort"] = self.effort
        if self.most_tokens:
            body["max_completion_tokens"] = self.most_tokens
        headers = {"Content-Type": "application/json", "User-Agent": "proofapply"}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        request = urllib.request.Request(  # noqa: S310 - checked in __post_init__
            f"{self.url.rstrip('/')}/chat/completions", json.dumps(body).encode(), headers
        )
        try:
            with self._open(request) as response:
                raw = response.read(_MAX_REPLY_BYTES + 1)
        except urllib.error.HTTPError as error:
            with error:
                if self.is_local and error.code == 404:  # What Ollama says about a missing model.
                    raise ChatError(f"This computer does not have the model {self.model}") from None
                raise ChatError(f"The model's server answered with error {error.code}") from None
        except (OSError, http.client.HTTPException) as error:
            hint = ". Is Ollama running?" if self.is_local else ""
            raise ChatError(f"Could not reach the model: {type(error).__name__}{hint}") from None
        if len(raw) > _MAX_REPLY_BYTES:
            raise ChatError("The reply is too long")
        return self._read(raw, len(instructions) + len(message))

    def _read(self, raw: bytes, sent_characters: int) -> str:
        try:
            data = json.loads(raw)
            choice = data["choices"][0]
            content = choice["message"]["content"]
            usage = data.get("usage") or {}
            read = int(usage.get("prompt_tokens") or 0)
            self.tokens_in += read
            self.tokens_out += int(usage.get("completion_tokens") or 0)
        except (ValueError, LookupError, TypeError, AttributeError, RecursionError):
            raise ChatError("The model's server sent something unexpected") from None
        if 0 < read < sent_characters / _MOST_CHARACTERS_PER_TOKEN:
            # Ollama cuts a long question without saying so, and then answers anyway.
            raise ChatError(
                "The model did not read the whole question."
                " Start Ollama with OLLAMA_CONTEXT_LENGTH=16384"
            )
        if choice.get("finish_reason") == "length":
            raise ChatError("The reply was cut off")
        if not isinstance(content, str) or not content.strip():
            raise ChatError("The model sent an empty reply")
        return content
