import json
import os
import subprocess
from pathlib import Path

import pytest
from proofapply_verifier import Verdict
from proofapply_verifier.chat import Chat

from claims import Claim, Place, Project
from evaluate import (
    Row,
    SavedAnswers,
    measure,
    read_labels,
    report,
    report_comparison,
    report_verifier,
)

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


def test_full_verifier_is_measured(project: Project, tmp_path: Path) -> None:
    def model(_: str, message: str) -> str:
        line = next(row for row in message.split("\n") if "FastAPI()" in row)
        number, _, quote = line.partition("| ")
        evidence = [{"line": int(number), "quote": quote}]
        return json.dumps({"explanation": "", "evidence": evidence, "answer": "supported"})

    claims = [
        claim(project, "CB-001", "technology", "Built with FastAPI.", Place("app.py", 3, 3)),
        claim(project, "CB-002", "technology", "Built with Flask.", Place("app.py", 1, 3)),
        claim(project, "CB-003", "feature", "Serves five FastAPI apps.", Place("app.py", 3, 3)),
        claim(project, "CB-004", "role", "Wrote the FastAPI app.", Place("app.py", 3, 3)),
    ]
    rows = measure(project, claims, {"CB-001"}, tmp_path / "copies", model)
    assert [row.result and row.result.passed for row in rows] == [True, False, False, None]
    text = "\n".join(report_verifier(rows))
    assert "covers 3 of 4 claims" in text
    assert "all        false claims let through 0 of 2, true claims passed 1 of 1" in text


def test_three_ways_of_asking_are_compared(project: Project, tmp_path: Path) -> None:
    def agree(_: str, message: str) -> str:
        """Says yes to everything, and quotes a real line if the lines have numbers."""
        rows = [row.partition("| ") for row in message.split("\n") if "FastAPI()" in row]
        evidence = [{"line": int(n), "quote": quote} for n, bar, quote in rows if bar]
        return json.dumps({"explanation": "", "evidence": evidence, "answer": "supported"})

    claims = [
        claim(project, "CB-001", "technology", "Built with FastAPI.", Place("app.py", 3, 3)),
        claim(project, "CB-002", "technology", "Uses FastAPI and Flask.", Place("app.py", 1, 3)),
        claim(project, "CB-003", "feature", "Serves five FastAPI apps.", Place("app.py", 3, 3)),
        claim(project, "CB-004", "role", "Wrote the FastAPI app.", Place("app.py", 3, 3)),
    ]
    rows = measure(project, claims, {"CB-001"}, tmp_path / "copies", agree, compare=True)
    assert [row.plain for row in rows] == [True, True, True, None]
    assert [row.model_agreed for row in rows] == [True, True, True, False]
    lines = list(report_comparison(rows))
    assert [line.split("through")[1].split(",")[0].strip() for line in lines[2:]] == [
        "2 of 2",
        "2 of 2",
        "0 of 2",
    ]
    assert all(line.endswith("true claims passed 1 of 1") for line in lines[2:])


def test_each_question_is_asked_once(tmp_path: Path) -> None:
    class Counting(Chat):
        asked = 0

        def __call__(self, instructions: str, message: str) -> str:
            self.asked += 1
            return f"answer {self.asked}"

    chat = Counting("small", {})
    path = tmp_path / "answers" / "small.json"
    saved = SavedAnswers(path, chat)
    assert [saved("a", "x"), saved("a", "x"), saved("b", "x")] == [
        "answer 1",
        "answer 1",
        "answer 2",
    ]
    assert SavedAnswers(path, chat)("b", "x") == "answer 2"
    assert chat.asked == 2


def test_the_labels_say_which_claims_they_are_about(tmp_path: Path) -> None:
    labels = {
        "CB-201": {"label": "supported", "note": ""},
        "CB-202": {"label": "not_supported", "note": ""},
        "CB-203": {"label": "docs_only", "note": ""},
        "CB-204": {"label": "unsure", "note": ""},
    }
    path = tmp_path / "held-out.first.json"
    path.write_text(json.dumps({"split": "held-out", "labels": labels}), encoding="utf-8")
    split, answers = read_labels(path)
    assert split == "held-out"
    assert answers == {"CB-201": True, "CB-202": False, "CB-203": False}
