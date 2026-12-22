from __future__ import annotations

import pytest
from conftest import BILAL, SARA

from proofapply_verifier import Candidate, Reason, Repo, Role, Verdict, check_technology

SETUP = "from langgraph.graph import StateGraph\n"


def check(builder, email: str = SARA, **options):
    return check_technology(builder.open(), "LangGraph", Candidate(frozenset({email}), **options))


def test_sole_author_built_it(make_repo) -> None:
    result = check(make_repo({"main.py": SETUP + "graph = StateGraph(dict)\n"}))
    assert result.verdict is Verdict.VERIFIED
    assert result.authorship.role is Role.BUILT
    assert result.evidence[0].by_candidate is True


def test_someone_elses_code_does_not_support_the_claim(make_repo) -> None:
    builder = make_repo()
    builder.commit({"main.py": SETUP + "graph = StateGraph(dict)\n"}, email=BILAL)
    builder.commit({"README.md": "Built with LangGraph\n"}, email=SARA)
    result = check(builder)
    assert (result.verdict, result.reason) == (Verdict.UNSUPPORTED, Reason.OTHER_AUTHOR)
    assert result.authorship.role is Role.NOT_AUTHOR


def test_small_part_is_contributed_to(make_repo) -> None:
    builder = make_repo()
    code = SETUP
    for number in range(4):
        code += f"graph{number} = StateGraph(dict)\n"
        builder.commit({"main.py": code}, email=BILAL)
    builder.commit({"main.py": code + "mine = StateGraph(dict)\n"}, email=SARA)
    result = check(builder)
    assert result.verdict is Verdict.VERIFIED
    assert result.authorship.role is Role.CONTRIBUTED
    assert (result.authorship.commits, result.authorship.total_commits) == (1, 5)
    assert (result.authorship.lines, result.authorship.total_lines) == (1, 5)
    # The candidate's own line is shown first.
    assert (result.evidence[0].line, result.evidence[0].by_candidate) == (6, True)


def test_mailmap_cannot_reassign_a_teammates_work(make_repo) -> None:
    builder = make_repo()
    builder.commit({"main.py": SETUP + "graph = StateGraph(dict)\n"}, email=BILAL)
    builder.commit({".mailmap": f"Sara <{SARA}> <{BILAL}>\n"}, email=SARA)
    # Git applies .mailmap from the repository itself when there is no working folder.
    repo = builder.open_bare()
    assert repo.git("log", "-1", "--format=%aE", "HEAD~1").strip().decode() == SARA
    result = check_technology(repo, "LangGraph", Candidate(frozenset({SARA})))
    assert result.authorship.role is Role.NOT_AUTHOR


def test_reformatting_does_not_take_over_the_lines(make_repo) -> None:
    builder = make_repo()
    body = "def build():\n{0}graph = StateGraph(dict)\n{0}return graph\n"
    builder.commit({"main.py": SETUP + body.format("  ")}, email=BILAL)
    builder.commit({"main.py": SETUP + body.format("    ")}, email=SARA)
    result = check(builder)
    assert result.authorship.role is Role.CONTRIBUTED
    assert result.authorship.lines == 0


def test_moving_a_file_does_not_hide_its_author(make_repo) -> None:
    builder = make_repo()
    builder.commit({"old.py": SETUP + "graph = StateGraph(dict)\n" * 5}, email=BILAL)
    builder.run("mv", "old.py", "new.py")
    builder.run("commit", "-q", "-m", "move", email=SARA)
    result = check(builder)
    assert result.authorship.role is Role.CONTRIBUTED
    assert result.authorship.lines == 0
    assert (result.authorship.commits, result.authorship.total_commits) == (1, 2)


def test_replaced_commits_are_ignored(make_repo) -> None:
    builder = make_repo()
    real = builder.commit({"main.py": SETUP + "graph = StateGraph(dict)\n"}, email=BILAL)
    tree = builder.run("rev-parse", f"{real}^{{tree}}")
    builder.commit({"README.md": "hello\n"}, email=SARA)
    fake = builder.run("commit-tree", tree, "-m", "fake", email=SARA)
    builder.run("replace", real, fake)
    assert check(builder).authorship.role is Role.NOT_AUTHOR


def test_missing_history_is_not_guessed(make_repo, tmp_path) -> None:
    builder = make_repo()
    builder.commit({"main.py": SETUP + "graph = StateGraph(dict)\n"}, email=BILAL)
    builder.commit({"other.py": "x = 1\n"}, email=SARA)
    shallow = tmp_path / "shallow"
    builder.run("clone", "-q", "--depth=1", f"file://{builder.folder}", str(shallow))
    result = check_technology(Repo.open(shallow), "LangGraph", Candidate(frozenset({SARA})))
    assert (result.verdict, result.reason) == (Verdict.UNCHECKED, Reason.HISTORY_MISSING)
    assert result.evidence[0].by_candidate is None


@pytest.mark.parametrize(
    "email", ["Sara-Dev@users.noreply.github.com", "123+sara-dev@users.noreply.github.com"]
)
def test_github_private_addresses_match_the_login(email: str) -> None:
    assert Candidate(github_login="sara-dev").wrote(email)


@pytest.mark.parametrize(
    "email",
    [
        "123+sara-dev2@users.noreply.github.com",
        "sara-dev@users.noreply.github.com.example.com",
        "x+sara-dev@users.noreply.github.com",
        "sara-dev@example.com",
        "",
    ],
)
def test_similar_addresses_do_not_match(email: str) -> None:
    assert not Candidate(github_login="sara-dev").wrote(email)


def test_unknown_address_is_not_called_someone_else(make_repo) -> None:
    builder = make_repo({"main.py": SETUP + "graph = StateGraph(dict)\n"})
    result = check(builder, email="sara@work.example.com")
    assert (result.verdict, result.reason) == (Verdict.UNCHECKED, Reason.NOT_IN_HISTORY)
    assert result.authorship.role is Role.NOT_FOUND
    assert result.evidence[0].by_candidate is None


def test_a_candidate_needs_an_identity() -> None:
    with pytest.raises(ValueError, match="needs"):
        Candidate(frozenset({" "}))
