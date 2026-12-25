import copy
import json
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from claims import ClaimsError, load

DATA = Path(__file__).parent.parent / "data"

GOOD: dict[str, Any] = {
    "split": "development",
    "note": "Some are false.",
    "projects": [
        {"id": "demo", "repository": "someone/demo", "commit": "a" * 40, "licence": "MIT"}
    ],
    "claims": [
        {
            "id": "CB-001",
            "project": "demo",
            "type": "technology",
            "claim": "Uses FastAPI.",
            "look_at": [{"path": "src/my app.py", "lines": [1, 9]}],
            "search": "fast api",
        },
        {
            "id": "CB-002",
            "project": "demo",
            "type": "role",
            "claim": "A person wrote it.",
            "look_at": [],
            "person": "someone",
        },
    ],
}


def write(folder: Path, raw: Any) -> Path:
    path = folder / "claims.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    return path


def test_the_development_claims_follow_the_rules() -> None:
    claims = load(DATA / "development.json")
    assert claims.split == "development"
    assert len(claims.claims) == 200
    assert set(Counter(claim.project.id for claim in claims.claims).values()) == {10, 15}


def test_the_held_out_claims_share_nothing_with_the_development_claims() -> None:
    development, held_out = load(DATA / "development.json"), load(DATA / "held-out.json")
    assert held_out.split == "held-out"
    assert len(held_out.claims) == 300
    assert set(Counter(claim.project.id for claim in held_out.claims).values()) == {15}
    assert not {c.id for c in development.claims} & {c.id for c in held_out.claims}
    for name in ("numbers.json", "written.json"):
        text = (DATA / name).read_text(encoding="utf-8")
        assert not [p.repository for p in held_out.projects if p.repository in text]
    used = {project.repository for project in development.projects}
    assert not used & {project.repository for project in held_out.projects}


def test_nobody_has_shared_an_ai_answer_for_the_held_out_claims() -> None:
    assert not list((DATA.parent / "labels").glob("held-out.ai*.json"))


def test_links_are_fixed_to_the_commit(tmp_path: Path) -> None:
    code, role = load(write(tmp_path, GOOD)).claims
    commit = "a" * 40
    assert code.links() == [
        (
            "src/my app.py, lines 1-9",
            f"https://github.com/someone/demo/blob/{commit}/src/my%20app.py#L1-L9",
        )
    ]
    assert code.search_link() == (
        "https://github.com/search?type=code&q=repo%3Asomeone%2Fdemo+fast+api"
    )
    assert role.links() == [
        ("Commits by someone", f"https://github.com/someone/demo/commits/{commit}/?author=someone")
    ]
    assert role.search_link() is None


def test_a_markdown_link_shows_its_lines(tmp_path: Path) -> None:
    raw = copy.deepcopy(GOOD)
    raw["claims"][0]["look_at"] = [{"path": "README.md", "lines": [3, 4]}]
    [(_, address)] = load(write(tmp_path, raw)).claims[0].links()
    assert address.endswith("/README.md?plain=1#L3-L4")


def change(key: str, value: Any, claim: int = 0) -> Callable[[dict[str, Any]], None]:
    return lambda raw: raw["claims"][claim].update({key: value})


def project(key: str, value: Any) -> Callable[[dict[str, Any]], None]:
    return lambda raw: raw["projects"][0].update({key: value})


@pytest.mark.parametrize(
    ("spoil", "message"),
    [
        (lambda raw: raw.pop("note"), "exactly these keys"),
        (lambda raw: raw.update(split=" "), "split and note must be text"),
        (lambda raw: raw.update(claims={}), "must be lists"),
        (lambda raw: raw["projects"].append(raw["projects"][0]), "listed twice"),
        (project("commit", "a" * 7), "40-character"),
        (project("repository", "https://github.com/someone/demo"), "owner/name"),
        (project("licence", None), "must be text"),
        (project("stars", "5"), "exactly these keys"),
        (change("answer", "supported"), "unknown keys: answer"),
        (change("id", "1"), "must look like CB-001"),
        (change("id", "CB-002"), "id used twice"),
        (change("project", "other"), "unknown project"),
        (change("type", "opinion"), "type must be one of"),
        (change("claim", 5), "must be text"),
        (change("claim", "A person wrote it."), "same text"),
        (change("look_at", []), "at least one place"),
        (change("look_at", [{"path": "a.py"}]), "exactly a path and lines"),
        (change("look_at", [{"path": "/etc/passwd", "lines": [1, 2]}]), "inside the repository"),
        (change("look_at", [{"path": "a/../../b", "lines": [1, 2]}]), "inside the repository"),
        (change("look_at", [{"path": "a.py", "lines": [3, 2]}]), "a first and a last line"),
        (change("look_at", [{"path": "a.py", "lines": [0, 2]}]), "a first and a last line"),
        (change("look_at", [{"path": "a.py", "lines": [1]}]), "a first and a last line"),
        (change("look_at", "a.py", claim=1), "must be a list"),
        (lambda raw: raw["claims"][1].pop("person"), "must name a GitHub user"),
        (lambda raw: raw["claims"][0].pop("type"), "must have these keys"),
    ],
)
def test_a_broken_file_is_refused(
    tmp_path: Path, spoil: Callable[[dict[str, Any]], Any], message: str
) -> None:
    raw = copy.deepcopy(GOOD)
    spoil(raw)
    with pytest.raises(ClaimsError, match=message):
        load(write(tmp_path, raw))


def test_every_problem_is_listed(tmp_path: Path) -> None:
    raw = copy.deepcopy(GOOD)
    raw["claims"][0]["type"] = "opinion"
    raw["claims"][1]["project"] = "other"
    with pytest.raises(ClaimsError) as caught:
        load(write(tmp_path, raw))
    assert len(str(caught.value).splitlines()) == 2


@pytest.mark.parametrize("text", ["", "{", "[]"])
def test_a_file_that_is_not_claims_is_refused(tmp_path: Path, text: str) -> None:
    path = tmp_path / "claims.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ClaimsError):
        load(path)


def test_a_missing_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ClaimsError, match="cannot be read"):
        load(tmp_path / "none.json")
