from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp import Client, StdioServerParameters, stdio_client
from proofapply_verifier import Candidate

from proofapply_mcp.projects import Projects
from proofapply_mcp.server import main, make_server

SARA = "sara@example.com"
APP = '''"""Retries requests 9 times."""
import httpx
from langgraph.graph import StateGraph

RETRY_LIMIT = 3


def retry_request(url):
    for _ in range(RETRY_LIMIT):
        httpx.get(url, timeout=5)


graph = StateGraph(dict)
graph.compile()
'''
LOOP = "for _ in range(RETRY_LIMIT):"
CLAIM = "Retries requests three times"

Commit = Callable[[Mapping[str, str]], Path]


@pytest.fixture
def commit(tmp_path: Path) -> Commit:
    folder = tmp_path / "demo"
    folder.mkdir()
    env = {
        "PATH": os.environ["PATH"],
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "sara",
        "GIT_AUTHOR_EMAIL": SARA,
        "GIT_COMMITTER_NAME": "sara",
        "GIT_COMMITTER_EMAIL": SARA,
    }

    def run(*command: str) -> None:
        subprocess.run(["git", *command], cwd=folder, env=env, check=True)

    def make(files: Mapping[str, str]) -> Path:
        for name, text in files.items():
            (folder / name).write_text(text)
        run("add", "-A")
        run("commit", "-q", "-m", "change")
        return folder

    run("init", "-q", "-b", "main")
    return make


def call(projects: Projects, tool: str, person: Candidate | None = None, **options: Any) -> str:
    """Speaks to the server like an AI tool, only without a second process."""

    async def talk() -> str:
        async with Client(make_server(projects, person)) as client:
            result = await client.call_tool(tool, options)
            text = "\n".join(getattr(item, "text", "") for item in result.content)
            return f"ERROR {text}" if result.is_error else text

    return anyio.run(talk)


def answer(kind: str, *quotes: tuple[int, str]) -> dict[str, Any]:
    evidence = [{"line": line, "quote": quote} for line, quote in quotes]
    return {"explanation": "Because.", "evidence": evidence, "answer": kind}


def test_tools_say_what_they_do(commit: Commit) -> None:
    async def talk() -> None:
        async with Client(make_server(Projects([str(commit({"app.py": APP}))]))) as client:
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
        assert set(tools) == {"list_projects", "list_technologies", "search_code", "check_claim"}
        for tool in tools.values():
            assert tool.description
            assert tool.annotations
            assert tool.annotations.read_only_hint

    anyio.run(talk)


def test_only_chosen_projects_can_be_read(commit: Commit) -> None:
    folder = commit({"app.py": APP})
    with Projects([str(folder)]) as projects:
        assert call(projects, "list_projects") == "demo"
        for name in ("/etc", "..", str(folder), "other"):
            reply = call(projects, "search_code", project=name, words="retry")
            assert reply.startswith("ERROR")
            assert "Choose one of: demo" in reply


def test_technologies_come_with_places(commit: Commit) -> None:
    with Projects([str(commit({"app.py": APP, "README.md": "Uses Kafka"}))]) as projects:
        reply = call(projects, "list_technologies", project="demo")
        assert "LangGraph: app.py:13" in reply
        assert "Kafka" not in reply
        me = call(projects, "list_technologies", Candidate(frozenset([SARA])), project="demo")
        assert "LangGraph (built)" in me
        assert "not shown" not in me


def test_work_that_is_not_theirs_is_listed_apart(commit: Commit) -> None:
    """The server once said "None", as if the project used nothing."""
    bilal = Candidate(frozenset(["bilal@example.com"]))
    with Projects([str(commit({"app.py": APP}))]) as projects:
        reply = call(projects, "list_technologies", bilal, project="demo")
        assert reply.startswith("In the code, but not shown to be this person's work:")
        assert "LangGraph (not in the history)" in reply
        assert "--email" in reply


def test_search_shows_code_without_comments(commit: Commit) -> None:
    with Projects([str(commit({"app.py": APP}))]) as projects:
        reply = call(projects, "search_code", project="demo", words="retry request")
        assert LOOP in reply
        assert "9 times" not in reply
        assert call(projects, "search_code", project="demo", words="zebra") == "Nothing found."


def test_claim_is_checked_in_steps(commit: Commit) -> None:
    folder = commit({"app.py": APP})
    with Projects([str(folder)]) as projects:
        first = call(projects, "check_claim", project="demo", claim=CLAIM)
        assert first.startswith("Question 1.")
        assert LOOP in first
        answers = [answer("supported", (1, "RETRY_LIMIT = 3"), (1, LOOP))]
        second = call(projects, "check_claim", project="demo", claim=CLAIM, answers=answers)
        assert second.startswith("Question 2.")
        assert "what one number counts" in second
        answers.append(answer("supported"))
        last = call(projects, "check_claim", project="demo", claim=CLAIM, answers=answers)
        assert last.startswith("PASSED.")
        assert "app.py:9" in last
        assert "confirm the claim" in last


@pytest.mark.parametrize(
    ("claim", "quote", "reason"),
    [
        ("Retries requests five times", LOOP, "a number in the claim"),
        ("Retries requests with Kafka", LOOP, "a name in the claim"),
        ("Retries requests", "retry(forever)", "code that is not there"),
        ("Retries requests with PyTorch", LOOP, "does not use a technology"),
    ],
)
def test_rules_overrule_the_ai_tool(commit: Commit, claim: str, quote: str, reason: str) -> None:
    with Projects([str(commit({"app.py": APP}))]) as projects:
        # Two answers, because it may add a line that it forgot to quote.
        answers = [answer("supported", (1, quote))] * 2
        reply = call(projects, "check_claim", project="demo", claim=claim, answers=answers)
        assert reply.startswith("NOT PASSED.")
        assert reason in reply


def test_work_of_others_does_not_pass(commit: Commit) -> None:
    bilal = Candidate(frozenset(["bilal@example.com"]))
    with Projects([str(commit({"app.py": APP}))]) as projects:
        reply = call(
            projects,
            "check_claim",
            bilal,
            project="demo",
            claim="Retries requests",
            answers=[answer("supported", (1, LOOP))],
        )
        assert reply.startswith("NOT PASSED.")
        assert "--email" in reply


def test_new_commits_are_seen(commit: Commit) -> None:
    with Projects([str(commit({"app.py": APP}))]) as projects:
        assert call(projects, "search_code", project="demo", words="zebra") == "Nothing found."
        commit({"zoo.py": "def feed_zebra():\n    return 1\n"})
        assert "feed_zebra" in call(projects, "search_code", project="demo", words="zebra")


def test_problems_are_explained(commit: Commit, tmp_path: Path) -> None:
    with Projects([str(tmp_path / "missing")]) as projects:
        assert call(projects, "list_technologies", project="missing").startswith("ERROR")
    with Projects([str(commit({"app.py": APP}))]) as projects:
        reply = call(projects, "check_claim", project="demo", claim="x" * 501)
        assert "A claim needs" in reply


def test_names() -> None:
    addresses = ["https://github.com/sara/demo.git", "."]
    assert Projects(addresses).names == ["sara/demo", Path.cwd().name]


def test_two_projects_with_the_same_name(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["/a/demo", "/b/demo"]) == 2
    assert "Two projects have the name demo" in capsys.readouterr().err


def test_real_process(commit: Commit) -> None:
    """The way AI tools start it. Nothing else may be printed, or the tool cannot read it."""
    folder = commit({"app.py": APP})

    async def talk() -> str:
        command = [sys.executable, "-c", "from proofapply_mcp.server import main; main()"]
        server = StdioServerParameters(command=command[0], args=[*command[1:], str(folder)])
        async with Client(stdio_client(server)) as client:
            result = await client.call_tool("search_code", {"project": "demo", "words": "retry"})
            return "\n".join(getattr(item, "text", "") for item in result.content)

    assert LOOP in anyio.run(talk)
