from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Callable, Mapping, Sequence
from importlib.util import find_spec
from pathlib import Path
from typing import Any

import pytest
from proofapply_verifier import Repo

from proofapply.ask import Reply
from proofapply.ledger import Project
from proofapply.profile import Entry, Profile

if find_spec("psycopg") is None:  # One computer does not need the hosted version.
    collect_ignore = ["test_hosted.py", "test_hosted_cli.py"]

SARA = "sara@example.com"
POST = """Junior AI Engineer at Acme Labs

You will build APIs with FastAPI and agents with LangGraph.
Experience with rate limiting is a plus.
"""
APP = """from fastapi import FastAPI

app = FastAPI()
MAX_REQUESTS = 10


def limit_requests(user, counts):
    if counts[user] >= MAX_REQUESTS:
        raise ValueError("too many requests")
"""
LIMIT = "Limits each user to 10 requests."
NO_NEWS = {"same_company": [], "facts": [], "searches": [], "finished": True}
"""What the company researcher says when it finds nothing."""
MATCHES = {"matches": [{"need": "N1", "claims": ["C1", "C2"]}]}
GRADES = {"answers": [{"pair": number, "answer": "yes"} for number in range(1, 5)]}


class Script:
    """Stands in for an AI model and gives prepared answers, one for each question.

    Two steps can ask at the same time, so each question gets the first answer that fits.
    """

    def __init__(self, *answers: Mapping[str, Any]) -> None:
        self.answers = list(answers)
        self.messages: list[str] = []
        self.pictures: list[str] = []

    def __call__[T: Reply](
        self,
        instructions: str,
        message: str,
        shape: type[T],
        pictures: Sequence[str] = (),
        *,
        think: bool = True,
    ) -> T:
        self.messages.append(message)
        self.pictures += pictures
        for answer in self.answers:
            if set(answer) == set(shape.model_fields):
                self.answers.remove(answer)
                return shape.model_validate_json(json.dumps(answer))
        for usual in (NO_NEWS, MATCHES, GRADES):
            if set(shape.model_fields) == set(usual):
                return shape.model_validate_json(json.dumps(usual))
        raise AssertionError(f"No answer prepared for {shape}")


def judge(_: str, message: str) -> str:
    """Agrees with everything and quotes every line it was shown."""
    rows = [line.split("| ", 1) for line in message.split("\n") if line.split("|")[0].isdigit()]
    evidence = [{"line": int(number), "quote": text} for number, text in rows]
    return json.dumps({"explanation": "Yes.", "evidence": evidence, "answer": "supported"})


@pytest.fixture
def make_project(tmp_path: Path) -> Callable[..., Project]:
    def make(name: str = "sara/demo", email: str = SARA, **files: str) -> Project:
        folder = tmp_path / name
        folder.mkdir(parents=True)
        for path, text in (files or {"app.py": APP}).items():
            (folder / path.replace("__", ".")).write_text(text)
        env = {"PATH": os.environ["PATH"], "GIT_CONFIG_GLOBAL": os.devnull}
        for who in ("AUTHOR", "COMMITTER"):
            env |= {f"GIT_{who}_NAME": "x", f"GIT_{who}_EMAIL": email}
        for command in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "x"]):
            subprocess.run(["git", *command], cwd=folder, env=env, check=True)
        return Project.load(name, Repo.open(folder, web_url=f"https://github.com/{name}"))

    return make


@pytest.fixture
def profile() -> Profile:
    return Profile(
        name="Sara Khan",
        email="sara.khan@example.com",
        links=("https://github.com/sara",),
        education=(Entry(title="BS Computer Science", place="FAST-NUCES", dates="2023-2027"),),
        commit_emails=(SARA,),
    )
