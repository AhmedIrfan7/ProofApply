import os
import subprocess
from pathlib import Path

import pytest
from conftest import APP, SARA
from proofapply_verifier import Candidate, Repo

from proofapply.job import known_names
from proofapply.ledger import Project, find_skills


@pytest.mark.parametrize(("extra", "found"), [(3, False), (4, True)])
def test_git_is_a_skill_after_enough_commits(
    make_project, tmp_path: Path, extra: int, found: bool
) -> None:
    name = make_project().name
    env = {"PATH": os.environ["PATH"], "GIT_CONFIG_GLOBAL": os.devnull}
    for who in ("AUTHOR", "COMMITTER"):
        env |= {f"GIT_{who}_NAME": "x", f"GIT_{who}_EMAIL": SARA}
    for _ in range(extra):
        subprocess.run(
            ["git", "commit", "-q", "--allow-empty", "-m", "x"],
            cwd=tmp_path / name,
            env=env,
            check=True,
        )
    project = Project.load(name, Repo.open(tmp_path / name, web_url="https://github.com/sara/demo"))
    candidate = Candidate(frozenset({SARA}), github_login="sara")
    skills = {skill.technology: skill for skill in find_skills([project], candidate)}
    assert ("Git" in skills) is found
    if found:
        assert skills["Git"].path == "5 commits"
        assert skills["Git"].link == "https://github.com/sara/demo/commits?author=sara"


def test_only_test_tools_count_when_just_the_tests_use_them(make_project) -> None:
    tests = "import pytest\nimport redis\n\nstore = redis.Redis()\npytest.skip('x')\n"
    project = make_project(app__py=APP, test_app__py=tests)
    names = {skill.technology for skill in find_skills([project], Candidate(frozenset({SARA})))}
    assert "pytest" in names
    assert "FastAPI" in names
    assert "Redis" not in names


def test_git_and_github_mean_the_same_need() -> None:
    assert known_names(["GitHub", "git", "FastAPI"]) == ("Git", "FastAPI")
