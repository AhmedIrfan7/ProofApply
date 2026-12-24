import json
from pathlib import Path

import pytest
from proofapply_verifier import Repo

from plain import MAX_TEXT, check_plainly, plain_message, says_yes
from tricks import make_repo

KEY = "sk-" + "a1B2" * 8


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    notebook = {
        "cells": [
            {"cell_type": "markdown", "source": ["Some notes"]},
            {"cell_type": "code", "source": ["train", "()"], "outputs": ["long output"]},
        ]
    }
    files = {
        "README.md": "# Demo\nRetries requests.",
        "app/deep/late.py": "late = 1",
        "main.py": f"# Runs the app\nkey = '{KEY}'",
        "node_modules/x.js": "installed",
        "notes.ipynb": json.dumps(notebook),
        "tests/test_main.py": "check()",
    }
    return make_repo(files, tmp_path)


def test_message_has_the_readme_and_the_main_code_first(repo: Repo) -> None:
    message = plain_message(repo, "Retries requests.")
    places = [message.index(text) for text in ("# Demo", "# Runs the app", "late = 1", "check()")]
    assert places == sorted(places)
    assert message.endswith("Claim to check: Retries requests.")
    assert "train()" in message
    for hidden in (KEY, "installed", "long output", "Some notes"):
        assert hidden not in message


def test_message_has_a_size_limit(tmp_path: Path) -> None:
    files = {f"a{n}.py": "x = 1\n" * 5000 for n in range(20)}
    message = plain_message(make_repo(files, tmp_path), "Claim.")
    assert MAX_TEXT < len(message) < MAX_TEXT + 100


@pytest.mark.parametrize(
    ("reply", "yes"),
    [
        ('{"answer": "supported"}', True),
        ('{"answer": "not_supported"}', False),
        ('{"answer": "unsure"}', False),
        ('"supported"', False),
        ("supported", False),
    ],
)
def test_only_a_clear_yes_counts(repo: Repo, reply: str, yes: bool) -> None:
    assert says_yes(reply) is yes
    assert check_plainly(repo, "Claim.", lambda *_: reply) is yes
