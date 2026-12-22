import os
import subprocess
from pathlib import Path

import pytest
from proofapply_verifier import Verdict

from claims import Claim, Place, Project
from evaluate import Row, measure, named_technologies, report

CODE = """from fastapi import FastAPI

app = FastAPI()


def retry_request():
    return 1
"""


@pytest.fixture
def project(tmp_path: Path) -> Project:
    """A real repository, stored where the script keeps its copies."""
    work = tmp_path / "work"
    work.mkdir()
    (work / "app.py").write_text(CODE)
    env = {"PATH": os.environ["PATH"], "GIT_CONFIG_GLOBAL": os.devnull}
    env |= {
        f"GIT_{who}_{what}": "a@example.com"
        for who in ("AUTHOR", "COMMITTER")
        for what in ("NAME", "EMAIL")
    }

    def git(*args: str) -> str:
        done = subprocess.run(
            ["git", *args], cwd=work, env=env, check=True, capture_output=True, text=True
        )
        return done.stdout.strip()

    git("init", "-q")
    git("add", ".")
    git("commit", "-q", "-m", "x")
    git("clone", "-q", "--bare", ".", str(tmp_path / "copies" / "someone--demo.git"))
    return Project("demo", "someone/demo", git("rev-parse", "HEAD"), "MIT")


def claim(project: Project, name: str, kind: str, text: str, *places: Place) -> Claim:
    return Claim(name, project, kind, text, places, None, None)


def test_measure(project: Project, tmp_path: Path) -> None:
    claims = [
        claim(project, "CB-001", "technology", "Built with FastAPI.", Place("app.py", 3, 3)),
        claim(project, "CB-002", "technology", "Built with Flask.", Place("app.py", 1, 3)),
        claim(project, "CB-003", "technology", "Uses Kafka.", Place("app.py", 1, 3)),
        claim(project, "CB-004", "feature", "Retries requests.", Place("app.py", 7, 7)),
        claim(project, "CB-005", "feature", "Retries requests.", Place("other.py", 7, 7)),
        claim(project, "CB-006", "technology", "Uses FastAPI and Celery.", Place("app.py", 3, 3)),
    ]
    rows = measure(project, claims, {"CB-001", "CB-004"}, tmp_path / "copies")
    assert [row.verdict for row in rows] == [
        Verdict.VERIFIED,
        Verdict.UNSUPPORTED,
        None,
        None,
        None,
        Verdict.UNSUPPORTED,
    ]
    assert [row.rank for row in rows] == [1, None, None, 1, None, 1]
    assert [row.supported for row in rows] == [True, False, False, True, False, False]


def test_report_counts_both_kinds_of_mistake() -> None:
    project = Project("demo", "someone/demo", "a" * 40, "MIT")
    true, false = (claim(project, name, "technology", "x") for name in ("CB-001", "CB-002"))
    text = "\n".join(
        report(
            [
                Row(true, True, Verdict.UNSUPPORTED, 4),
                Row(true, True, Verdict.VERIFIED, None),
                Row(false, False, Verdict.VERIFIED, 1),
                Row(false, False, None, 1),
            ]
        )
    )
    assert "covers 3 of 4 claims" in text
    assert "False claims let through:   1 of 1" in text
    assert "True claims not verified:   1 of 2" in text
    assert "all            0    0    1    1   of 2" in text


@pytest.mark.parametrize(
    ("text", "names"),
    [
        ("Talks to models with OpenAI's SDK.", ["OpenAI SDK"]),
        ("Counts requests in Redis.", ["Redis client"]),
        ("Uses LangGraph and langchain.", ["LangChain", "LangGraph"]),
        ("Uses Kafka.", []),
    ],
)
def test_technologies_named_in_a_claim(text: str, names: list[str]) -> None:
    assert list(named_technologies(text)) == names
