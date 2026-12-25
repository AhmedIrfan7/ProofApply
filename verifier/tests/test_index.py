from __future__ import annotations

import json

import pytest
from conftest import needs_odd_names

from proofapply_verifier import Limits, PieceKind, Repo, build_index
from proofapply_verifier.cli import find
from proofapply_verifier.index import split_words

APP = """import os
from langgraph.graph import StateGraph as Graph

LIMIT = 5
NAME = "demo"


class Agent(Base):
    kind = "helper"

    @cached
    def build(self):
        def inner():
            return 1

        return Graph(dict)

    after = 2


async def hash_password(text):
    return text


hash_password("x")
"""


def spans(index) -> list[tuple[str | None, int, int]]:
    return [(piece.name, piece.line, piece.end_line) for piece in index.pieces]


def test_python_is_split_into_functions_classes_and_loose_code(make_repo) -> None:
    index = build_index(make_repo({"app.py": APP}).open())
    assert spans(index) == [
        (None, 4, 5),
        ("Agent", 8, 9),
        ("Agent.build", 11, 16),
        ("Agent", 18, 18),
        ("hash_password", 21, 22),
        (None, 25, 25),
    ]
    build = index.pieces[2]
    assert build.text.startswith("    @cached\n    def build")
    assert build.uses == ("langgraph.graph.StateGraph",)
    assert build.link == f"https://github.com/sara/demo/blob/{index.commit}/app.py#L11-L16"


def test_class_that_starts_with_a_method_keeps_its_first_line(make_repo) -> None:
    code = "class A(Base):\n    def run(self):\n        pass\n\n\nclass B: pass\n"
    index = build_index(make_repo({"a.py": code}).open())
    assert spans(index) == [("A", 1, 1), ("A.run", 2, 3), ("B", 6, 6)]


def test_long_loose_code_is_split(make_repo) -> None:
    code = "".join(f"x{n} = {n}\n" for n in range(100))
    index = build_index(make_repo({"a.py": code}).open())
    assert spans(index) == [(None, 1, 40), (None, 41, 80), (None, 81, 100)]


def test_code_is_found_by_the_package_behind_a_short_name(make_repo) -> None:
    index = build_index(make_repo({"app.py": APP, "other.py": "def graph_colour(): pass\n"}).open())
    assert index.search("Built with LangGraph")[0].piece.name == "Agent.build"


@pytest.mark.parametrize(
    ("words", "expected"),
    [
        ("Hashes passwords", "hash_password"),
        ("a limit of five", None),
    ],
)
def test_words_are_matched_in_other_forms(make_repo, words: str, expected: str | None) -> None:
    index = build_index(make_repo({"app.py": APP}).open())
    assert index.search(words)[0].piece.name == expected


def test_docs_are_left_out_unless_asked_for(make_repo) -> None:
    index = build_index(make_repo({"README.md": "# Demo\nUses Kafka.\n", "a.py": "x = 1\n"}).open())
    assert index.search("Kafka") == []
    (hit,) = index.search("Kafka", include_docs=True)
    assert hit.piece.kind is PieceKind.DOCS
    assert hit.piece.link is not None
    assert hit.piece.link.endswith("/README.md?plain=1#L1-L3")


def test_text_at_the_top_of_a_file_is_not_code(make_repo) -> None:
    code = '"""Streams data\nwith Kafka."""\n\nLIMIT = 1\n'
    index = build_index(make_repo({"a.py": code, "only.py": '"""Kafka."""\n'}).open())
    assert [(p.path, p.kind.value, p.line, p.end_line) for p in index.pieces] == [
        ("a.py", "docs", 1, 2),
        ("a.py", "code", 4, 4),
        ("only.py", "docs", 1, 1),
    ]
    assert index.search("Kafka") == []


def test_tests_come_after_the_code_they_test(make_repo) -> None:
    code = "def retry_request():\n    pass\n"
    index = build_index(make_repo({"tests/test_a.py": code, "z/a.py": code}).open())
    assert [hit.piece.path for hit in index.search("retry request")] == [
        "z/a.py",
        "tests/test_a.py",
    ]


def test_a_long_function_is_found_by_its_name(make_repo) -> None:
    body = "".join(f"    step_{n}(value{n}, other{n})\n" for n in range(120))
    small = {f"part{n}.py": f"def part_{n}(claim):\n    return claim\n" for n in range(30)}
    files = {"main.py": f"def verify_claim(claim):\n{body}", **small}
    hits = build_index(make_repo(files).open()).search("Verifies claims", limit=5)
    assert hits[0].piece.name == "verify_claim"


def test_data_does_not_hide_the_code(make_repo) -> None:
    rows = ",\n".join('  "Send emails and write emails about emails"' for _ in range(400))
    code = {f"mail{n}.py": f"def send_email_{n}(text):\n    post(text)\n" for n in range(6)}
    index = build_index(make_repo({"claims.json": f"[\n{rows}\n]\n", **code}).open())
    paths = [hit.piece.path for hit in index.search("Sends emails", limit=10)]
    assert paths.index("claims.json") == 0
    assert paths.count("claims.json") == 4  # Two of ten places, and two that no code needs.
    assert {*paths[2:8]} == {*code}

    only_data = build_index(make_repo({"claims.json": f"[\n{rows}\n]\n"}).open())
    assert len(only_data.search("Sends emails", limit=10)) == 10


def test_other_files_are_split_by_lines_and_headings(make_repo) -> None:
    builder = make_repo(
        {
            "Dockerfile": "FROM python:3.13\nUSER app\n",
            "ui/App.jsx": "line\n" * 90,
            "guide.md": "intro\n# One\ntext\n## Two\ntext",
            "requirements.txt": "flask\n",
        }
    )
    index = build_index(builder.open())
    found = {(p.path, p.kind.value, p.line, p.end_line) for p in index.pieces}
    assert found == {
        ("Dockerfile", "settings", 1, 3),
        ("requirements.txt", "settings", 1, 2),
        ("ui/App.jsx", "code", 1, 40),
        ("ui/App.jsx", "code", 41, 80),
        ("ui/App.jsx", "code", 81, 91),
        ("guide.md", "docs", 1, 1),
        ("guide.md", "docs", 2, 3),
        ("guide.md", "docs", 4, 5),
    }


def test_notebook_cells(make_repo) -> None:
    cells = [
        {"cell_type": "markdown", "source": ["Trains a forest"]},
        {"cell_type": "code", "source": ["import x\n", "forest = x.train()"], "outputs": []},
    ]
    notebook = json.dumps({"cells": cells, "metadata": {}}, indent=1)
    index = build_index(make_repo({"a.ipynb": notebook}).open())
    (hit,) = index.search("forest")
    assert (hit.piece.cell, hit.piece.line, hit.piece.end_line) == (2, 1, 2)
    assert len(index.search("forest", include_docs=True)) == 2


def test_installed_and_generated_files_are_left_out(make_repo) -> None:
    files = {
        "node_modules/a/index.js": "kafka",
        ".venv/lib/a.py": "kafka = 1",
        "package-lock.json": '{"kafka": 1}',
        "app.min.js": "kafka",
        "photo.png": b"kafka",
    }
    assert build_index(make_repo(files).open()).pieces == ()


def test_files_that_cannot_be_read_are_listed(make_repo) -> None:
    files = {
        "old.py": "print 'hello'\n",
        "mixed.py": b"a = 1\rb = 2\n",
        "deep.py": "x = " + "(" * 5000 + ")" * 5000,
        "bad.ipynb": "{",
        "big.js": "x" * 300,
        "good.py": "x = 1\n",
    }
    builder = make_repo(files)
    repo = Repo.open(builder.folder, limits=Limits(max_file_bytes=20_000))
    assert set(build_index(repo).unread) == {"old.py", "mixed.py", "deep.py", "bad.ipynb"}
    small = Repo.open(builder.folder, limits=Limits(max_file_bytes=200))
    assert "big.js" in build_index(small).unread


def test_empty_repository_and_empty_question(make_repo) -> None:
    empty = build_index(make_repo({"photo.png": b"x"}).open())
    assert empty.search("anything") == []
    index = build_index(make_repo({"app.py": APP}).open())
    assert index.search("") == index.search("the of !?") == []
    assert len(index.search("agent graph password demo", limit=2)) == 2


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("StateGraph", {"stategraph", "stat", "graph"}),
        ("hash_password", {"hash", "password"}),
        ("OPENAI_API_KEY", {"openai", "api", "kei"}),
        ("1,536 dimensions", {"1536", "dimension"}),
        ("50_000", {"50000"}),
        ("ten retries", {"10", "retri"}),
        ("temperature=0.2", {"temperatur", "0.2"}),
        ("the of it", set()),
        ("CVs, IDs and VMs", {"cv", "id", "vm"}),
        ("Runs less", {"run", "les"}),
        ("café", {"café"}),
    ],
)
def test_split_words(text: str, words: set[str]) -> None:
    assert set(split_words(text)) == words


@pytest.mark.parametrize(
    "group",
    [
        ("hashes", "hashing", "hashed", "hash"),
        ("cache", "caching"),
        ("retries", "retry", "retrying"),
    ],
)
def test_common_endings_are_ignored(group: tuple[str, ...]) -> None:
    assert len({tuple(split_words(word)) for word in group}) == 1


@needs_odd_names
def test_find_command(make_repo, capsys: pytest.CaptureFixture[str]) -> None:
    builder = make_repo({"app.py": APP, "a\x1b[2J.py": "def hash_password(): pass\n"})
    assert find([str(builder.folder), "Hashes passwords"]) == 0
    text = capsys.readouterr().out
    assert "app.py, lines 21-22  hash_password" in text
    assert "\x1b" not in text

    assert find([str(builder.folder), "blockchain"]) == 0
    assert "Nothing found." in capsys.readouterr().out

    assert find([str(builder.folder / "missing"), "x"]) == 2
    assert "Error" in capsys.readouterr().err


def test_a_function_in_other_languages_stays_in_one_piece(make_repo) -> None:
    body = "    total += 1;\n" * 28
    page = "export const Page = () => {\n  useState(1);\n};\n"
    files = {
        "a.kt": f"val a = 3\n\nfun load() {{\n{body}}}\n\nprivate fun save(a: Int) {{\n{body}}}\n",
        "b.tsx": 'import { useState } from "react";\n' + page,
        "c.java": f"class Store {{\n{body}{body}  }}\n",
    }
    index = build_index(make_repo(files).open())
    pieces = {(piece.path, piece.name, piece.line, piece.end_line) for piece in index.pieces}
    assert {("a.kt", "load", 1, 33), ("a.kt", "save", 34, 64)} <= pieces
    [found] = [piece for piece in index.pieces if piece.path == "b.tsx"]
    assert (found.name, found.uses) == ("Page", ("react.useState",))
    assert index.search("save total")[0].piece.name == "save"


@pytest.mark.parametrize(
    ("code", "name"),
    [
        ("public static int add(int a, int b) {", "add"),
        ("  async load(id: string): Promise<void> {", "load"),
        ("export default function Page() {", "Page"),
        ("const run = async (a) => {", "run"),
        ("pub fn start(&self) -> bool {", "start"),
        ("func (s *Server) Listen() error {", "Listen"),
        ("impl<T> Store<T> {", "Store"),
        ("if (ready) {", None),
        ("total += count(rows);", None),
    ],
)
def test_names_in_other_languages(make_repo, code: str, name: str | None) -> None:
    [piece] = build_index(make_repo({"a.ts": code + "\n"}).open()).pieces
    assert piece.name == name
