from __future__ import annotations

import textwrap

import pytest

from proofapply_verifier.pysource import UnreadableSourceError, UseKind, analyse


def proof(source: str, *packages: str) -> list[tuple[int, UseKind, str]]:
    report = analyse(textwrap.dedent(source).encode(), packages or ("langgraph",))
    return [(use.line, use.kind, use.symbol) for use in report.uses if use.kind.is_proof]


def test_finds_a_call() -> None:
    source = """\
    from langgraph.graph import StateGraph

    graph = StateGraph(dict)
    """
    assert proof(source) == [(3, UseKind.CALL, "langgraph.graph.StateGraph")]


@pytest.mark.parametrize(
    ("source", "kind"),
    [
        ("import langgraph.graph\nlanggraph.graph.StateGraph(dict)", UseKind.CALL),
        ("import langgraph.graph as lg\nlg.StateGraph(dict)", UseKind.CALL),
        ("from langgraph import graph\ngraph.StateGraph(dict).compile()", UseKind.CALL),
        ("from langgraph.graph import State\nclass Mine(State): ...", UseKind.BASE_CLASS),
        ("from langgraph.func import task\n@task\ndef run(): ...", UseKind.DECORATOR),
        ("from langgraph.graph import END\nnext_step = END", UseKind.REFERENCE),
        ("def run():\n    from langgraph.graph import END\n    return END", UseKind.REFERENCE),
        ("import langgraph\nasync def run():\n    await langgraph.go()", UseKind.CALL),
        ("import langgraph\nx = [langgraph.go(i) for i in range(3)]", UseKind.CALL),
        ("import langgraph\nx = lambda i: langgraph.go(i)", UseKind.CALL),
        (
            "try:\n    from langgraph.graph import END\n"
            "except ImportError:\n    END = None\nx = END",
            UseKind.REFERENCE,
        ),
    ],
)
def test_counts_real_use(source: str, kind: UseKind) -> None:
    assert [found[1] for found in proof(source)] == [kind]


@pytest.mark.parametrize(
    "source",
    [
        pytest.param("from langgraph.graph import StateGraph", id="import only"),
        pytest.param("from langgraph.graph import END\nEND", id="bare name"),
        pytest.param("from langgraph.graph import *\nStateGraph(dict)", id="star import"),
        pytest.param("# langgraph\nx = 'from langgraph.graph import StateGraph'", id="text"),
        pytest.param('"""Uses langgraph.graph.StateGraph(dict)."""', id="docstring"),
        pytest.param("StateGraph(dict)", id="no import"),
        pytest.param("import langgraph_helpers\nlanggraph_helpers.go()", id="similar name"),
        pytest.param("from .langgraph import go\ngo()", id="relative import"),
        pytest.param("if False:\n    import langgraph\n    langgraph.go()", id="never runs"),
        pytest.param("import langgraph\nif 0:\n    langgraph.go()", id="use never runs"),
        pytest.param("import langgraph\ndef f(langgraph):\n    langgraph.go()", id="parameter"),
        pytest.param("import langgraph\nx = [langgraph.go() for langgraph in y]", id="loop name"),
        pytest.param(
            "import langgraph\ndef f():\n    langgraph = 1\n    print(langgraph)", id="local"
        ),
        pytest.param(
            "def f():\n    import langgraph\ndef g():\n    langgraph.go()", id="other scope"
        ),
        pytest.param(
            "class A:\n    import langgraph\n    def f(self):\n        langgraph.go()", id="class"
        ),
        pytest.param("from langgraph.graph import S\ndef f(x: S) -> S: ...", id="annotation"),
        pytest.param("from langgraph.graph import S\nx: list[S] = []", id="annotated variable"),
        pytest.param(
            "from typing import TYPE_CHECKING\n"
            "if TYPE_CHECKING:\n    import langgraph\nlanggraph.go()",
            id="type checking only",
        ),
        pytest.param("import langgraph\nlanggraph.set(enabled=False)", id="switched off"),
    ],
)
def test_ignores_what_is_not_use(source: str) -> None:
    assert proof(source) == []


def test_parts_of_a_shared_package_are_kept_apart() -> None:
    source = "import google.adk\nimport google.cloud\ngoogle.cloud.go()"
    assert proof(source, "google.adk") == []
    assert proof(source, "google.cloud") == [(3, UseKind.CALL, "google.cloud.go")]
    assert proof("from google import adk\nadk.go()", "google.adk") == [
        (2, UseKind.CALL, "google.adk.go")
    ]


@pytest.mark.parametrize(
    "source",
    [
        pytest.param(b"print 'python 2'", id="python 2"),
        pytest.param(b"x = 1\0", id="null byte"),
        pytest.param(b"x = 1\ry = 2\r", id="old line endings"),
        pytest.param(b"x = " + b"-" * 200_000 + b"1", id="very deep"),
        pytest.param(b"x = " + b"(" * 5_000 + b")" * 5_000, id="many brackets"),
        pytest.param(b"# coding: nonsense\nx = 1", id="bad encoding"),
    ],
)
def test_hostile_files_are_reported_not_fatal(source: bytes) -> None:
    with pytest.raises(UnreadableSourceError):
        analyse(source, ("langgraph",))


def test_long_attribute_chains_do_not_crash() -> None:
    source = b"import langgraph\nx = langgraph" + b".a" * 50_000
    try:
        report = analyse(source, ("langgraph",))
    except UnreadableSourceError:
        return
    assert len(report.uses) == 1
