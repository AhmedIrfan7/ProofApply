"""The work runs in another process, so every function here has to be a plain one."""

import os
import sys
import tempfile
import time
from functools import partial
from pathlib import Path

import pytest
from proofapply_verifier import GitError
from proofapply_verifier.chat import Chat
from proofapply_verifier.verify import ANSWER_SCHEMA

from proofapply import apart
from proofapply.apart import ApartError, Bounds, Tell, run_apart
from proofapply.ask import ChatModel


def fine(word: str, tell: Tell) -> str:
    tell("Working")
    return word * 2


def refuse(_: Tell) -> str:
    raise GitError("No such project")


def break_down(_: Tell) -> str:
    raise RuntimeError("a secret detail")


def fill_memory(_: Tell) -> str:
    return "x" * 10**10


def spin(_: Tell) -> str:
    while True:
        pass


def wait(_: Tell) -> str:
    time.sleep(60)
    return ""


def leave_files(tell: Tell) -> str:
    folder = tempfile.mkdtemp()
    Path(folder, "copy.txt").write_text("x")
    tell(folder)
    return spin(tell)


def test_result_and_progress_come_back() -> None:
    said: list[str] = []
    assert run_apart(partial(fine, "ab"), said.append) == "abab"
    assert said == ["Working"]


def ask_both(ask: ChatModel, judge: Chat, _: Tell) -> str:
    return f"{ask.model} {judge.model} {ask.key}"


def test_models_can_be_sent_to_the_other_process() -> None:
    ask = ChatModel("writer", "https://models.example/v1", "made-up-key")
    work = partial(ask_both, ask, Chat("judge", ANSWER_SCHEMA))
    assert run_apart(work, print) == "writer judge made-up-key"


def test_known_problems_are_explained() -> None:
    with pytest.raises(ApartError, match="No such project"):
        run_apart(refuse, print)


def test_details_of_our_own_mistakes_stay_in_the_log() -> None:
    with pytest.raises(RuntimeError) as caught:
        run_apart(break_down, print)
    assert "secret" not in str(caught.value)


@pytest.mark.parametrize(
    ("work", "bounds", "message"),
    [
        pytest.param(
            fill_memory,
            Bounds(memory_bytes=10**9),
            "too much memory",
            marks=pytest.mark.skipif(sys.platform != "linux", reason="only Linux has this limit"),
        ),
        (spin, Bounds(cpu_seconds=1), "too much memory or time"),
        (wait, Bounds(total_seconds=1), "too long"),
    ],
)
def test_limits_end_the_work(work: object, bounds: Bounds, message: str) -> None:
    with pytest.raises(ApartError, match=message):
        run_apart(work, print, bounds)


def test_time_is_limited_without_help_from_the_system(monkeypatch: pytest.MonkeyPatch) -> None:
    """As on Windows."""
    ended: list[int] = []
    monkeypatch.setattr(os, "_exit", ended.append)
    apart._watch_time(0)
    assert ended == [1]


def test_copies_are_deleted_even_after_a_hard_stop() -> None:
    said: list[str] = []
    with pytest.raises(ApartError):
        run_apart(leave_files, said.append, Bounds(cpu_seconds=2))
    (folder,) = said
    assert not Path(folder).exists()
