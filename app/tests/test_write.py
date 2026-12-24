import pytest
from conftest import Script
from proofapply_verifier import Role, Verdict

from proofapply.job import Job
from proofapply.ledger import Claim, Ledger, Place, Skill
from proofapply.write import says_nothing_about_the_student, write

JOB = Job(title="AI Engineer", company="Acme Labs", needs=())


def claim(id: str, project: str = "sara/demo", passed: bool = True) -> Claim:
    return Claim(
        id=id,
        project=project,
        text=f"Does {id}.",
        needs=(),
        commit="a" * 40,
        verdict=Verdict.REVIEW,
        reason="",
        passed=passed,
        role=Role.BUILT,
        evidence=(Place(path="a.py", cell=None, line=1, text="x", link=None),),
        explanation=None,
    )


SKILL = Skill(
    technology="FastAPI", project="sara/demo", commit="a" * 40, role=None, path="a.py", link=None
)


def plan(**changes: object) -> dict[str, object]:
    return {"projects": [], "skills": [], "email_claims": [], "opening": ""} | changes


def test_writer_can_only_choose_checked_claims() -> None:
    ledger = Ledger([claim("C1"), claim("C2", "sara/two"), claim("C3", passed=False)], [SKILL])
    draft = write(
        JOB,
        ledger,
        Script(
            plan(
                projects=[
                    {"project": "sara/two", "claims": ["C2", "C2", "C1", "C3", "C99"]},
                    {"project": "made/up", "claims": ["C1"]},
                ],
                skills=["Kubernetes", "FastAPI"],
                email_claims=["C3", "C1", "C2"],
                opening="Your work on search tools for hospitals looks useful.",
            )
        ),
    )
    assert draft.claim_ids == ("C2",)
    assert draft.skills == ("FastAPI",)
    assert draft.email_claims == ("C2",)
    assert draft.opening


def test_useless_choice_falls_back_to_the_claims_in_order() -> None:
    ledger = Ledger([claim(f"C{n}") for n in range(1, 7)], [])
    draft = write(JOB, ledger, Script(plan(opening="I have 5 years of experience.")))
    assert draft.claim_ids == ("C1", "C2", "C3", "C4")
    assert draft.email_claims == ("C1", "C2", "C3")
    assert draft.opening == ""


def test_nothing_to_choose_from_asks_no_model() -> None:
    draft = write(JOB, Ledger([claim("C1", passed=False)], [SKILL]), Script())
    assert (draft.claim_ids, draft.skills) == ((), ("FastAPI",))


def test_dropping_claims_removes_empty_projects() -> None:
    ledger = Ledger([claim("C1"), claim("C2", "sara/two")], [])
    draft = write(JOB, ledger, Script(plan())).without(["C2"])
    assert [item.project for item in draft.projects] == ["sara/demo"]
    assert draft.email_claims == ("C1",)


@pytest.mark.parametrize(
    ("sentence", "safe"),
    [
        ("Making hospital records easy to search is a problem worth solving.", True),
        ("The AI Engineer role at Acme Labs combines research and real products.", True),
        ("I have strong Python skills.", False),
        ("I built three agents.", False),
        ("My background fits this role.", False),
        ("The focus on LangGraph agents is exciting.", False),
        ("Serving 2 million users is exciting.", False),
        ("The partnership with Google is exciting.", False),
        ("See https://example.com for more.", False),
        ("", False),
        ("word " * 40, False),
    ],
)
def test_free_sentence_may_not_talk_about_the_student(sentence: str, safe: bool) -> None:
    assert says_nothing_about_the_student(sentence, JOB) is safe
