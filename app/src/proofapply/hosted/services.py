"""AI services that a student can use with their own key.

A fixed list. If a student could type any address, they could make our server open addresses
inside our own network.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from proofapply_verifier.chat import Chat
from proofapply_verifier.verify import ANSWER_SCHEMA

from ..ask import ChatModel

SERVICES = {
    "OpenAI": "https://api.openai.com/v1",
    "Anthropic": "https://api.anthropic.com/v1",
    "Google Gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "OpenRouter": "https://openrouter.ai/api/v1",
    "Groq": "https://api.groq.com/openai/v1",
}


@dataclass(frozen=True)
class OwnKey:
    """Lives as long as one request and the work it starts. Never saved, never logged."""

    url: str
    model: str
    key: str = field(repr=False)

    @classmethod
    def read(cls, headers: Mapping[str, str]) -> OwnKey | None:
        key, model = headers.get("x-own-key", ""), headers.get("x-model", "")
        url = SERVICES.get(headers.get("x-service", ""))
        if not key:
            return None
        if url is None:
            raise ValueError("Choose one of the AI services in the list")
        if not re.fullmatch(r"[\w./:@+-]{1,100}", model, re.ASCII):
            raise ValueError("Enter the name of a model, such as claude-haiku-5-5")
        if not re.fullmatch(r"[!-~]{8,400}", key):
            raise ValueError("This does not look like an API key")
        return cls(url, model, key)

    def models(self) -> tuple[ChatModel, Chat]:
        return (
            ChatModel(self.model, self.url, self.key),
            Chat(self.model, ANSWER_SCHEMA, self.url, self.key),
        )
