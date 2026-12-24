import json

from conftest import APP, LIMIT, SARA, Script, judge
from proofapply_verifier import Candidate, Role

from proofapply.investigate import Budget, investigate
from proofapply.job import Job, Need

JOB = Job(
    title="Engineer",
    company="Acme",
    needs=(Need(id="N1", summary="Rate limits", quote="x", required=True, technologies=()),),
)
PERSON = Candidate(frozenset({SARA}))


def idea(claim: str, project: str = "sara/demo", *needs: str) -> dict[str, object]:
    return {"project": project, "claim": claim, "needs": list(needs)}


def turn(*claims: object, search: str = "", finished: bool = False) -> dict[str, object]:
    searches = [{"project": "sara/demo", "words": search}] if search else []
    return {"claims": list(claims), "searches": searches, "finished": finished}


def test_agent_searches_and_every_claim_is_checked(make_project) -> None:
    model = Script(
        turn(search="limit requests"),
        turn(
            idea(LIMIT, "sara/demo", "N1", "N9"), idea("Limits users to 50 requests."), search="app"
        ),
        turn(finished=True),
    )
    claims = investigate(JOB, [make_project()], PERSON, model, judge)
    assert [(claim.id, claim.passed) for claim in claims] == [("C1", True), ("C2", False)]
    assert claims[0].needs == ("N1",)
    assert claims[0].role is Role.BUILT
    assert claims[0].evidence[0].link is not None

    first, second, third = model.messages
    assert "'app.py'" in first
    assert "MAX_REQUESTS" not in first
    assert "MAX_REQUESTS" in second
    assert "Limits each user to 10 requests. -> accepted" in third
    assert "turned down (a number in the claim is not in the quoted code: 50)" in third


def test_agent_cannot_repeat_itself_or_use_unknown_projects(make_project) -> None:
    model = Script(
        turn(search="limit"),
        turn(idea(LIMIT), idea("limits each user to 10 requests!"), search="limit"),
        turn(idea(LIMIT), idea("Limits users.", "other/repo"), search="limit"),
        turn(),
    )
    claims = investigate(JOB, [make_project()], PERSON, model, judge)
    assert len(claims) == 1
    assert "You did not search for anything new." in model.messages[2]


def test_the_same_thing_in_other_words_is_checked_once(make_project) -> None:
    again = "Limits every user to 10 requests."
    other = "Raises an error for users with too many requests."
    model = Script(
        turn(search="limit"),
        turn(idea(LIMIT, "sara/demo", "N1")),
        turn(idea(again), idea(other)),
        turn(),
    )
    said: list[str] = []
    claims = investigate(JOB, [make_project()], PERSON, model, judge, tell=said.append)
    assert [claim.text for claim in claims] == [LIMIT, other]
    assert said[2] == "Searching the code, round 3 of at most 8. Claims: 1"
    assert "Needs without an accepted claim: none" in model.messages[2]


def test_a_claim_needs_code_that_the_agent_has_seen(make_project) -> None:
    model = Script(turn(idea(LIMIT)), turn(), turn(idea(LIMIT)))
    assert investigate(JOB, [make_project()], PERSON, model, judge) == []
    assert len(model.messages) == 2


def test_agent_gets_a_second_chance_to_search(make_project) -> None:
    model = Script(turn(finished=True), turn(search="limit"), turn(idea(LIMIT)), turn())
    (claim,) = investigate(JOB, [make_project()], PERSON, model, judge)
    assert claim.passed


def test_budget_is_a_hard_limit(make_project) -> None:
    project = make_project()
    checks = 0

    def count(instructions: str, message: str) -> str:
        nonlocal checks
        checks += 1
        return json.dumps({"explanation": "", "evidence": [], "answer": "not_supported"})

    endless = Script(
        *(turn(*(idea(f"Limits {n} {k}") for k in "abc"), search=f"a{n}") for n in range(99))
    )
    claims = investigate(JOB, [project], PERSON, endless, count, Budget(turns=99, claims_checked=7))
    assert len(claims) == 7
    assert checks <= 14

    endless = Script(*(turn(search=f"word{n}") for n in range(99)))
    assert investigate(JOB, [project], PERSON, endless, count, Budget(turns=4)) == []
    assert len(endless.messages) == 4


def test_someone_elses_code_is_no_claim(make_project) -> None:
    other = make_project("sara/other", email="bilal@example.com", app__py=APP)
    model = Script(turn(), turn(idea(LIMIT, "sara/other")), turn(), turn())
    (claim,) = investigate(JOB, [other], PERSON, model, judge)
    assert not claim.passed
