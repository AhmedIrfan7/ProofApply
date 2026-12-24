"""One way to ask any AI model a question and get back data of a known shape."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

from proofapply_verifier.chat import LOCAL, Chat, ChatError
from pydantic import BaseModel, ConfigDict, ValidationError

_TRIES = 2


class Reply(BaseModel):
    """The shape of a model's answer. Anything extra or missing makes it invalid."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class AskModel(Protocol):
    def __call__[T: Reply](
        self,
        instructions: str,
        message: str,
        shape: type[T],
        pictures: Sequence[str] = (),
        *,
        think: bool = True,
    ) -> T:
        """Without thinking, a model on your own computer answers several times faster."""
        ...


@dataclass
class ChatModel:
    model: str
    url: str = LOCAL
    key: str | None = field(default=None, repr=False)
    most_tokens: int | None = None
    tokens_in: int = field(default=0, init=False)
    tokens_out: int = field(default=0, init=False)

    def __call__[T: Reply](
        self,
        instructions: str,
        message: str,
        shape: type[T],
        pictures: Sequence[str] = (),
        *,
        think: bool = True,
    ) -> T:
        chat = Chat(
            self.model,
            shape.model_json_schema(),
            self.url,
            self.key,
            most_tokens=self.most_tokens,
        )
        if not think and chat.is_local:  # Paid services may not know this setting.
            chat.effort = "none"
        try:
            for _ in range(_TRIES):
                try:
                    return shape.model_validate_json(chat(instructions, message, pictures))
                except ValidationError:
                    continue  # Small models sometimes break the format. Ask once more.
        finally:
            self.tokens_in += chat.tokens_in
            self.tokens_out += chat.tokens_out
        raise ChatError("The model did not answer in the format we asked for")
