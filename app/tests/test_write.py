import pytest
from conftest import Script
from proofapply_verifier import Role, Verdict

from proofapply.job import Job, Need
from proofapply.ledger import Claim, Ledger, Place, Skill
from proofapply.research import Company, Fact
from proofapply.write import Before, Draft, says_nothing_about_the_student, write

JOB = Job(title="AI Engineer", company="Acme Labs", needs=())


def claim(id: str, project: str = "sara/demo", passed: bool = True, needs: str = "") -> Claim:
    return Claim(
        id=id,
        project=project,
        text=f"Does {id}.",
        needs=tuple(needs.split()),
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
    return {
        "projects": [],
        "skills": [],
        "email_claims": [],
        "opening": "Tools for clinics matter to patients.",
    } | changes


def test_writer_can_only_choose_checked_claims() -> None:
    ledger = Ledger(
        claims=[claim("C1"), claim("C2", "sara/two"), claim("C3", passed=False)], skills=[SKILL]
    )
    draft = write(
        JOB,
        ledger.usable,
        ledger.skills,
        Company(),
        Script(
            plan(
                projects=[
                    {"project": "two", "claims": ["C2", "C2", "C1", "C3", "C99"]},
                    {"project": "made/up", "claims": ["C1"]},
                ],
                skills=["Kubernetes", "FastAPI"],
                email_claims=["C3", "C1", "C2"],
                opening="Your work on search tools for hospitals looks useful.",
            )
        ),
    )
    # Every claim stays under its own project.
    assert {item.project: item.claims for item in draft.projects} == {
        "sara/two": ("C2",),
        "sara/demo": ("C1",),
    }
    assert draft.skills == ("FastAPI",)
    assert draft.email_claims == ("C1", "C2")
    assert draft.opening


def test_useless_choice_falls_back_to_the_claims_in_order() -> None:
    ledger = Ledger(claims=[claim(f"C{n}") for n in range(1, 9)])
    draft = write(
        JOB,
        ledger.usable,
        ledger.skills,
        Company(),
        Script(plan(opening="I have 5 years of experience."), {"opening": "I am an expert."}),
    )
    assert draft.claim_ids == ("C1", "C2", "C3", "C4", "C5", "C6")
    assert draft.email_claims == ("C1", "C2", "C3")
    assert draft.opening == ""


def test_checked_claims_fill_the_needs_that_the_model_forgot() -> None:
    needs = [
        Need(id=f"N{n}", summary="x", quote="x", required=True, technologies=())
        for n in range(1, 5)
    ]
    claims = [
        claim("C1", needs="N1"),
        claim("C2", needs="N1"),
        claim("C3", passed=False, needs="N2"),
        claim("C4", needs="N2 N3"),
        claim("C5", "sara/two", needs="N3"),
        claim("C6", "sara/two", needs="N4"),
    ]
    choice = plan(projects=[{"project": "sara/demo", "claims": ["C1"]}])
    job = JOB.model_copy(update={"needs": tuple(needs)})
    draft = write(job, Ledger(claims=claims).usable, [], Company(), Script(choice))
    assert {item.project: item.claims for item in draft.projects} == {
        "sara/demo": ("C1", "C4"),
        "sara/two": ("C6",),
    }


def test_projects_that_the_student_picked_stay_while_there_is_room() -> None:
    claims = [claim(f"C{n}", f"sara/{n % 6}") for n in range(18)]
    choice = plan(projects=[{"project": "sara/5", "claims": ["C17"]}])
    draft = write(JOB, claims, [], Company(), Script(choice))
    assert [(item.project, item.claims) for item in draft.projects] == [
        ("sara/5", ("C17",)),
        ("sara/0", ("C0", "C6")),
        ("sara/1", ("C1", "C7")),
        ("sara/2", ("C2", "C8")),
    ]
    last = Before(draft, wish="Only my fifth project")
    choice["opening"] = "Tools for schools matter to teachers."
    draft = write(JOB, claims, [], Company(), Script(choice), last)
    assert [item.project for item in draft.projects] == ["sara/5"]


@pytest.mark.parametrize(("projects", "most"), [(1, 6), (2, 6), (3, 4)])
def test_fewer_projects_have_room_for_more_claims(projects: int, most: int) -> None:
    model = Script(plan())
    claims = [claim(f"C{n}", f"sara/{n}") for n in range(projects)]
    write(JOB, claims, [], Company(), model)
    assert f"Choose up to {most} claims for each project." in model.messages[0]


def test_a_wish_is_stronger_than_unanswered_needs() -> None:
    need = Need(id="N1", summary="x", quote="x", required=True, technologies=())
    job = JOB.model_copy(update={"needs": (need,)})
    claims = [claim("C1"), claim("C2", needs="N1")]
    choice = plan(projects=[{"project": "sara/demo", "claims": ["C1"]}])
    last = Draft(projects=(), skills=(), email_claims=(), opening="")
    for wish, expected in (("", ("C1", "C2")), ("Shorter", ("C1",))):
        draft = write(job, claims, [], Company(), Script(choice), Before(last, wish=wish))
        assert draft.claim_ids == expected


def test_nothing_to_choose_from_asks_no_model() -> None:
    draft = write(
        JOB, Ledger(claims=[claim("C1", passed=False)]).usable, [SKILL], Company(), Script()
    )
    assert (draft.claim_ids, draft.skills) == ((), ("FastAPI",))


def test_dropping_claims_removes_empty_projects() -> None:
    ledger = Ledger(claims=[claim("C1"), claim("C2", "sara/two")])
    draft = write(JOB, ledger.usable, ledger.skills, Company(), Script(plan())).without(["C2"])
    assert [item.project for item in draft.projects] == ["sara/demo"]
    assert draft.email_claims == ("C1",)


@pytest.mark.parametrize(
    ("sentence", "safe"),
    [
        ("Making hospital records easy to search is a problem worth solving.", True),
        ("The AI Engineer role at Acme Labs combines research and real products.", True),
        ("I am interested in how Acme Labs designs and delivers safe agents.", True),
        ("Acme Labs's work building tools for clinics matters to patients.", True),
        ("I admire how your team built search for hospitals.", True),
        ("I built agents like the ones at Acme Labs.", False),
        ("Having developed similar agents, I admire Acme Labs.", False),
        ("I am interested in Acme Labs because I trained models before.", False),
        ("Acme Labs builds agents that match my projects.", False),
        ("Building agents for years led me to Acme Labs.", False),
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


def test_opening_may_use_names_that_we_found_out_about_the_company() -> None:
    sentence = "Acme Labs helps clinics in Lahore keep their records in MediSafe."
    fact = Fact(text="Acme Labs makes MediSafe.", quote="MediSafe, used in Lahore", source="x")
    assert not says_nothing_about_the_student(sentence, JOB)
    assert says_nothing_about_the_student(sentence, JOB, Company(facts=(fact,)))


def test_the_model_gets_a_second_chance_for_the_opening() -> None:
    good = "I am interested in how Acme Labs helps clinics."
    model = Script(plan(opening="I built agents."), {"opening": good})
    draft = write(JOB, [claim("C1")], [], Company(), model)
    assert draft.opening == good
    assert "This one cannot be used: I built agents." in model.messages[1]


def test_opening_may_use_words_of_the_post() -> None:
    sentence = "I am interested in how Acme Labs keeps its APIs fast."
    need = Need(id="N1", summary="x", quote="Build APIs", required=True, technologies=())
    assert not says_nothing_about_the_student(sentence, JOB)
    assert says_nothing_about_the_student(sentence, JOB.model_copy(update={"needs": (need,)}))


def test_skills_that_the_post_names_come_first() -> None:
    skills = [
        SKILL.model_copy(update={"technology": name}) for name in ("Python", "React", "Redis")
    ]
    need = Need(id="N1", summary="Caching", quote="x", required=True, technologies=("redis",))
    job = Job(title="Engineer", company="Acme", needs=(need,))
    draft = write(job, [claim("C1")], skills, Company(), Script(plan(skills=["React"])))
    assert draft.skills == ("Redis", "React", "Python")
