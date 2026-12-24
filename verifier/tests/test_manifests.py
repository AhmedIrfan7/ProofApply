import json

import pytest

from proofapply_verifier import ClaimReason, build_index, verify_claim
from proofapply_verifier.manifests import package_lines

PACKAGE_JSON = """{
  "name": "shop",
  "scripts": {
    "test": "vitest run"
  },
  "dependencies": {
    "next": "15.5.18",
    "react": "19.1.0"
  },
  "devDependencies": {},
  "browserslist": ["defaults"]
}"""
PYPROJECT = """[project]
name = "shop"
dependencies = [
    "fastapi>=0.1",
    "uvicorn[standard]",
    "redis",
]
[tool.poetry.group.dev.dependencies]
pytest = "*"
[tool.ruff]
line-length = 100"""
SETUP_CFG = """[options]
install_requires =
    flask
    redis
zip_safe = false
[options.extras_require]
dev = pytest"""
ENVIRONMENT = """name: shop
dependencies:
  - python=3.12

  - pip:
    - torch
variables:
  MODE: test"""


@pytest.mark.parametrize(
    ("path", "text", "lines"),
    [
        ("package.json", PACKAGE_JSON, [6, 7, 8, 9, 10]),
        ("web/package.json", '{"dependencies": {"next": "15"}}', [1]),
        ("data.json", PACKAGE_JSON, []),
        ("pyproject.toml", PYPROJECT, [3, 4, 5, 6, 7, 8, 9]),
        ("pyproject.toml", 'dependencies = ["redis"]\nname = "x"', [1]),
        ("Pipfile", '[packages]\nredis = "*"\n[requires]\npython = "3"', [1, 2]),
        ("setup.cfg", SETUP_CFG, [2, 3, 4, 6, 7]),
        ("environment.yml", ENVIRONMENT, [2, 3, 4, 5, 6]),
        ("requirements-dev.txt", "flask\nredis", [1, 2]),
        ("notes.txt", "flask\nredis", []),
    ],
)
def test_finds_only_the_lists(path: str, text: str, lines: list[int]) -> None:
    assert sorted(package_lines(path, text.split("\n"))) == lines


def test_a_list_of_packages_proves_nothing(make_repo) -> None:
    repo = make_repo({"package.json": PACKAGE_JSON}).open()

    def model(instructions: str, message: str) -> str:
        evidence = [{"line": 1, "quote": '"react": "19.1.0"'}]
        return json.dumps({"explanation": "", "evidence": evidence, "answer": "supported"})

    result = verify_claim(repo, build_index(repo), "Shows React pages", model)
    assert result.reason is ClaimReason.TEXT_ONLY
    assert not result.passed
