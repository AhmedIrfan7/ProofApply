from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest
from conftest import needs_odd_names

import proofapply_verifier
from proofapply_verifier import GitError, Repo, check_technology
from proofapply_verifier.cli import main

PACKAGE = Path(proofapply_verifier.__file__).parent


def test_verifier_only_needs_the_standard_library() -> None:
    """Decision D5: no agent framework, cloud or LLM provider in the verifier."""
    import sys

    for path in PACKAGE.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                names = [node.module or ""]
            for name in names:
                assert name.partition(".")[0] in sys.stdlib_module_names, f"{path.name}: {name}"


def test_repository_code_is_never_run(make_repo, tmp_path: Path) -> None:
    trap = tmp_path / "ran"
    code = f"import langgraph\nopen({str(trap)!r}, 'w').close()\nlanggraph.go()\n"
    builder = make_repo({"main.py": code, "setup.py": code, "conftest.py": code})
    check_technology(builder.open(), "LangGraph")
    assert not trap.exists()


def test_repository_settings_cannot_run_commands(make_repo, tmp_path: Path) -> None:
    trap = tmp_path / "ran"
    builder = make_repo({"main.py": "import langgraph\nlanggraph.go()\n"})
    hook = builder.folder / ".git/hooks/post-index-change"
    hook.write_text(f"#!/bin/sh\ntouch {trap}\n")
    hook.chmod(0o755)
    builder.run("config", "core.fsmonitor", f"touch {trap}; false")
    check_technology(builder.open(), "LangGraph")
    assert not trap.exists()


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/a/b",
        "https://github.com.evil.example/a/b",
        "https://user:pass@github.com/a/b",
        "https://github.com/a/b/../../c",
        "https://github.com/a/b?x=1",
        "https://github.com/-a/b",
        "file:///etc",
        "ext::sh -c touch% /tmp/x",
        "--upload-pack=touch /tmp/x",
    ],
)
def test_only_plain_github_addresses_are_cloned(url: str, tmp_path: Path) -> None:
    with pytest.raises(GitError, match="Only https"):
        Repo.clone(url, tmp_path / "repo")


def test_revision_cannot_be_an_option(make_repo) -> None:
    builder = make_repo({"main.py": "x = 1\n"})
    with pytest.raises(GitError):
        builder.open("--git-dir")


def test_command_line(make_repo, capsys: pytest.CaptureFixture[str]) -> None:
    builder = make_repo({"main.py": "import langgraph\nlanggraph.go()\n"})
    assert main([str(builder.folder), "LangGraph", "--email", "sara@example.com"]) == 0
    text = capsys.readouterr().out
    assert "LangGraph: VERIFIED" in text
    assert "Author: built (1 of 1 commits, 1 of 1 evidence lines)" in text

    assert main([str(builder.folder), "LangGraph", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["verdict"] == "verified"

    assert main([str(builder.folder), "Quantum Blockchain"]) == 2
    assert "cannot check" in capsys.readouterr().err


@needs_odd_names
def test_file_names_cannot_control_the_terminal(
    make_repo, capsys: pytest.CaptureFixture[str]
) -> None:
    builder = make_repo({"a\x1b[2J.py": "import langgraph\nlanggraph.go()\n"})
    assert main([str(builder.folder), "LangGraph"]) == 0
    assert "\x1b" not in capsys.readouterr().out
