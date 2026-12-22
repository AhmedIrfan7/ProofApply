from __future__ import annotations

import json
from typing import Any

import pytest
from conftest import BILAL, SARA

from proofapply_verifier import Candidate, Limits, Reason, Repo, Role, Verdict, check_technology
from proofapply_verifier.notebook import UnreadableNotebookError, read_notebook

IMPORT = "from langgraph.graph import StateGraph"
USE = "graph = StateGraph(dict)"


def cell(*lines: str, kind: str = "code", output: str | None = None) -> dict[str, Any]:
    source = [f"{line}\n" for line in lines[:-1]] + list(lines[-1:])
    made: dict[str, Any] = {"cell_type": kind, "metadata": {}, "source": source}
    if kind == "code":
        shown = [] if output is None else [{"output_type": "stream", "text": [output]}]
        made |= {"execution_count": None, "outputs": shown}
    return made


def notebook(*cells: dict[str, Any], language: str = "python", indent: int | None = 1) -> str:
    data = {
        "cells": list(cells),
        "metadata": {"language_info": {"name": language}},
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    return json.dumps(data, indent=indent)


def check(make_repo, content: str | bytes, technology: str = "LangGraph"):
    return check_technology(make_repo({"work.ipynb": content}).open(), technology)


def test_import_and_use_in_different_cells(make_repo) -> None:
    content = notebook(cell("# Notes", kind="markdown"), cell(IMPORT), cell("x = 1", USE))
    result = check(make_repo, content)
    assert result.verdict is Verdict.VERIFIED
    (item,) = result.evidence
    assert (item.cell, item.line, item.symbol) == (3, 2, "langgraph.graph.StateGraph")
    # The link opens the notebook's source at the line that holds this code.
    address, _, number = item.link.partition("#L")
    assert address.endswith("/work.ipynb?plain=1")
    assert USE in content.splitlines()[int(number) - 1]


@pytest.mark.parametrize(
    "extra",
    [
        ("!pip install langgraph", "%matplotlib inline"),
        ("files = !ls", "where = %pwd"),
        ("%%time",),
        ("%%capture output",),
        ("if True:", "    !pip install langgraph"),
        ("graph?",),
    ],
)
def test_notebook_commands_do_not_hide_the_code_around_them(make_repo, extra) -> None:
    result = check(make_repo, notebook(cell(*extra, IMPORT, USE)))
    assert result.verdict is Verdict.VERIFIED
    assert result.evidence[0].line == len(extra) + 2


def test_timed_code_counts(make_repo) -> None:
    content = notebook(cell(IMPORT), cell("%time graph = StateGraph(dict)"))
    result = check_technology(
        make_repo({"work.ipynb": content}).open(), "LangGraph", Candidate(frozenset({SARA}))
    )
    assert result.authorship.role is Role.BUILT


@pytest.mark.parametrize(
    "cells",
    [
        pytest.param([cell(IMPORT, USE, kind="markdown")], id="text cell"),
        pytest.param([cell(IMPORT, USE, kind="raw")], id="raw cell"),
        pytest.param([cell("print(1)", output=f"{IMPORT}\n{USE}")], id="saved output"),
        pytest.param([cell("!pip install langgraph")], id="install"),
        pytest.param([cell("%%bash", IMPORT, USE)], id="shell cell"),
        pytest.param([cell("%%writefile notes.txt", IMPORT, USE)], id="text file"),
        pytest.param([cell(IMPORT)], id="import only"),
        pytest.param([cell(IMPORT), cell("%%writefile app.py", USE)], id="separate program"),
        pytest.param([cell("%%writefile a.py", IMPORT), cell(USE)], id="written, not imported"),
    ],
)
def test_what_is_not_proof(make_repo, cells) -> None:
    assert check(make_repo, notebook(*cells)).verdict is Verdict.UNSUPPORTED


def test_python_file_written_from_a_cell_counts(make_repo) -> None:
    app = cell("%%writefile app.py", "import streamlit as st", 'st.title("Hello")')
    result = check(make_repo, notebook(app), "Streamlit")
    assert [(item.cell, item.line) for item in result.evidence] == [(1, 3)]


def test_install_line_is_reported_as_a_mention(make_repo) -> None:
    result = check(make_repo, notebook(cell("!pip install -q langgraph", "x = 1")))
    assert result.reason is Reason.MENTIONED
    assert result.mentions[0].path == "work.ipynb"


def test_broken_cell_does_not_hide_the_others(make_repo) -> None:
    content = notebook(cell("def oops(:"), cell(IMPORT), cell("print 'old'"), cell(USE))
    result = check(make_repo, content)
    assert result.verdict is Verdict.VERIFIED
    assert result.evidence[0].cell == 4


def test_package_only_in_a_broken_cell_is_not_ruled_out(make_repo) -> None:
    result = check(make_repo, notebook(cell("x = 1"), cell(IMPORT, "graph = StateGraph(")))
    assert (result.verdict, result.reason) == (Verdict.UNCHECKED, Reason.UNREAD_FILES)


@pytest.mark.parametrize("shape", ["single text", "one line file", "old format", "byte order mark"])
def test_other_ways_of_saving_a_notebook(make_repo, shape: str) -> None:
    content: str | bytes = notebook(cell(IMPORT, USE))
    if shape == "single text":
        content = notebook({"cell_type": "code", "source": f"{IMPORT}\n{USE}\n"})
    elif shape == "one line file":
        content = notebook(cell(IMPORT, USE), indent=None)
    elif shape == "old format":
        old = {"cell_type": "code", "language": "python", "input": [f"{IMPORT}\n", USE]}
        content = json.dumps({"worksheets": [{"cells": [old]}], "metadata": {}, "nbformat": 3})
    else:
        content = b"\xef\xbb\xbf" + notebook(cell(IMPORT, USE)).encode()
    result = check(make_repo, content)
    assert [(item.cell, item.line) for item in result.evidence] == [(1, 2)]


@pytest.mark.parametrize(
    "content",
    [
        pytest.param("import langgraph {", id="not JSON"),
        pytest.param('["import langgraph"]', id="not a notebook"),
        pytest.param('{"note": "import langgraph"}', id="no cells"),
        pytest.param('{"cells": "import langgraph"}', id="cells are text"),
        pytest.param('{"a": "import langgraph", "cells": ' + "[" * 100_000, id="very deep"),
        pytest.param(b'{"cells": [], "a": "import langgraph \xff"}', id="bad text"),
        pytest.param(notebook(cell("import langgraph"), language="R"), id="other language"),
    ],
)
def test_hostile_notebooks_are_reported_not_fatal(make_repo, content: str | bytes) -> None:
    result = check(make_repo, content)
    assert (result.verdict, result.reason) == (Verdict.UNCHECKED, Reason.UNREAD_FILES)


def test_odd_cells_are_skipped() -> None:
    cells = [1, None, {}, {"cell_type": "code"}, {"cell_type": "code", "source": [1, "x = 1"]}]
    odd = json.dumps({"cells": cells})
    assert [line.text for line in read_notebook(odd.encode()).programs[0]] == ["x = 1"]
    with pytest.raises(UnreadableNotebookError):
        read_notebook(b"{}")


def test_hidden_line_breaks_cannot_shift_the_evidence(make_repo) -> None:
    result = check(make_repo, notebook(cell("x = 1\ry = 2", IMPORT, USE)))
    assert result.verdict is Verdict.UNCHECKED


def test_automatic_copies_are_ignored(make_repo) -> None:
    builder = make_repo({".ipynb_checkpoints/work-checkpoint.ipynb": notebook(cell(IMPORT, USE))})
    assert check_technology(builder.open(), "LangGraph").verdict is Verdict.UNSUPPORTED


# Who wrote it


def authorship(builder, limits: Limits | None = None):
    repo = Repo.open(builder.folder, limits=limits)
    return check_technology(repo, "LangGraph", Candidate(frozenset({SARA})))


def test_running_and_saving_again_does_not_take_over_the_code(make_repo) -> None:
    builder = make_repo()
    builder.commit({"work.ipynb": notebook(cell(IMPORT, USE))}, email=BILAL)
    rerun = notebook(cell(IMPORT, USE, output="new output"), indent=2)
    builder.commit({"work.ipynb": rerun}, email=SARA)
    builder.commit({"work.ipynb": notebook(cell(IMPORT, USE), indent=None)}, email=SARA)
    result = authorship(builder)
    assert result.authorship.role is Role.CONTRIBUTED
    assert (result.authorship.lines, result.authorship.total_lines) == (0, 1)
    assert (result.authorship.commits, result.authorship.total_commits) == (2, 3)


def test_adding_a_line_below_does_not_take_over_the_line_above(make_repo) -> None:
    builder = make_repo()
    builder.commit({"work.ipynb": notebook(cell(IMPORT, USE))}, email=BILAL)
    builder.commit({"work.ipynb": notebook(cell(IMPORT, USE, "x = 1"))}, email=SARA)
    assert authorship(builder).authorship.lines == 0


def test_repeated_lines_belong_to_whoever_added_each_one(make_repo) -> None:
    builder = make_repo()
    builder.commit({"work.ipynb": notebook(cell(IMPORT, USE))}, email=BILAL)
    more = notebook(cell(IMPORT, USE), cell(f"  {USE}".strip()), cell(USE))
    builder.commit({"work.ipynb": more}, email=SARA)
    result = authorship(builder)
    assert (result.authorship.lines, result.authorship.total_lines) == (2, 3)
    assert result.authorship.role is Role.BUILT


def test_renamed_notebook_keeps_its_author(make_repo) -> None:
    builder = make_repo()
    filler = [cell(f"value_{number} = {number}") for number in range(20)]
    builder.commit({"old.ipynb": notebook(cell(IMPORT, USE), *filler)}, email=BILAL)
    builder.run("mv", "old.ipynb", "new.ipynb")
    builder.run("commit", "-q", "-m", "move", email=SARA)
    result = authorship(builder)
    assert (result.authorship.commits, result.authorship.total_commits) == (1, 2)
    assert result.authorship.lines == 0


def test_damaged_old_version_is_skipped(make_repo) -> None:
    builder = make_repo()
    builder.commit({"work.ipynb": "<<<<<<< conflict"}, email=BILAL)
    builder.commit({"work.ipynb": notebook(cell(IMPORT, USE))}, email=SARA)
    assert authorship(builder).authorship.lines == 1


def test_history_too_large_to_read_is_not_guessed(make_repo) -> None:
    builder = make_repo()
    big = notebook(cell(IMPORT, USE, output="x" * 5_000))
    builder.commit({"work.ipynb": big}, email=BILAL)
    builder.commit({"work.ipynb": notebook(cell(IMPORT, USE))}, email=SARA)
    result = authorship(builder, Limits(max_notebook_bytes=2_000))
    assert (result.verdict, result.reason) == (Verdict.UNCHECKED, Reason.HISTORY_MISSING)


def test_lines_without_a_known_author_still_count_in_the_total(make_repo) -> None:
    """Code added while merging belongs to no ordinary commit. It must not help anyone."""
    builder = make_repo()
    builder.commit({"work.ipynb": notebook(cell(IMPORT, USE))}, email=SARA)
    builder.run("checkout", "-q", "-b", "side")
    builder.commit({"other.txt": "x"}, email=BILAL)
    builder.run("checkout", "-q", "main")
    builder.run("merge", "-q", "--no-ff", "--no-commit", "side")
    merged = notebook(cell(IMPORT, USE, "a = StateGraph(int)", "b = StateGraph(str)"))
    builder.commit({"work.ipynb": merged}, email=BILAL)
    result = authorship(builder)
    assert (result.authorship.lines, result.authorship.total_lines) == (1, 3)
    assert result.authorship.role is Role.CONTRIBUTED


@pytest.mark.parametrize("keep_original", [True, False])
def test_copying_a_teammates_notebook_does_not_earn_the_code(make_repo, keep_original) -> None:
    builder = make_repo()
    content = notebook(cell(IMPORT, USE), *[cell(f"value_{n} = {n}") for n in range(20)])
    builder.commit({"theirs.ipynb": content}, email=BILAL)
    if not keep_original:
        builder.run("rm", "-q", "theirs.ipynb")
    builder.commit({"mine.ipynb": content}, email=SARA)
    result = authorship(builder)
    assert result.authorship.lines == 0
    assert result.authorship.role is Role.CONTRIBUTED
