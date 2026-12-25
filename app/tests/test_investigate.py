import json

import pytest
from conftest import APP, LIMIT, SARA, Script, judge
from proofapply_verifier import Candidate, Role

from proofapply.investigate import Budget, describe, investigate
from proofapply.job import Job, Need
from proofapply.ledger import Skill, full_name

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
    assert "Some code of sara/demo:" in first
    assert "MAX_REQUESTS" in first
    assert "Results in sara/demo for 'limit requests':" in second
    assert "Limits each user to 10 requests. -> accepted" in third
    assert "turned down (a number in the claim is not in the quoted code: 50)" in third


def headlines(*claims: str) -> dict[str, object]:
    return {"claims": [{"claim": claim, "needs": ["N1", "N9"]} for claim in claims]}


def test_a_readme_gives_ideas_but_proves_nothing(make_project) -> None:
    readme = "# Demo\n\nLimits each user to 10 requests and sends 7 reports a day."
    first = make_project(app__py=APP, README__md=readme)
    second = make_project("sara/shop", app__py=APP, README__md=readme)
    false = "Sends each user 7 requests a day."
    model = Script(
        headlines(
            LIMIT, false, "Stores a count in memory.", "Raises an error.", "Uses a web framework."
        ),
        headlines(),
        turn(finished=True),
    )
    said: list[str] = []
    claims = investigate(JOB, [first, second], PERSON, model, judge, tell=said.append)
    assert [(claim.text, claim.passed) for claim in claims][:2] == [(LIMIT, True), (false, False)]
    assert len(claims) == 4  # Two projects share the eight claims of the start.
    assert claims[0].needs == ("N1",)
    assert "Suggest 4 claims." in model.messages[0]
    assert f"{LIMIT} -> accepted" in model.messages[2]
    assert said[:3] == [
        *("Reading what demo is for", "Reading what demo is for"),
        "Reading what demo is for. Claims checked: 1, passed: 1",
    ]
    assert "Reading what shop is for. Claims checked: 4, passed: 3" in said


def test_agent_hears_what_was_wrong_at_the_start(make_project) -> None:
    project = make_project(app__py=APP, README__md="# Demo\n\nLimits requests.")
    model = Script(headlines("Calls limit_requests for each user."), turn(), turn())
    assert investigate(JOB, [project], PERSON, model, judge) == []
    news = model.messages[1].partition("Not used, because of a problem:")[2]
    assert "limit_requests is a name inside the code" in news


def test_start_counts_for_the_budget(make_project) -> None:
    project = make_project(app__py=APP, README__md="# Demo\n\nLimits requests.")
    other = make_project("sara/shop", app__py=APP, README__md="# Shop\n\nLimits requests.")
    model = Script(headlines(*(f"Limits {number} requests." for number in range(20, 28))))
    claims = investigate(JOB, [project, other], PERSON, model, judge, Budget(claims_checked=3))
    assert len(claims) == 3
    assert len(model.messages) == 1


def test_agent_cannot_repeat_itself_or_use_unknown_projects(make_project) -> None:
    model = Script(
        turn(search="limit"),
        turn(idea(LIMIT), idea("limits each user to 10 requests!"), search="limit"),
        turn(idea(LIMIT), idea("Limits users.", "other/repo"), search="limit"),
        turn(),
    )
    claims = investigate(JOB, [make_project()], PERSON, model, judge)
    assert len(claims) == 1
    assert "There is no more code to show." in model.messages[2]


def test_the_same_thing_in_other_words_is_checked_once(make_project) -> None:
    again = "Limits every user to 10 requests."
    other = "Builds a web app with FastAPI."
    model = Script(
        turn(search="limit"),
        turn(idea(LIMIT, "sara/demo", "N1")),
        turn(idea(again), idea(other)),
        turn(),
    )
    said: list[str] = []
    claims = investigate(JOB, [make_project()], PERSON, model, judge, tell=said.append)
    assert [claim.text for claim in claims] == [LIMIT, other]
    assert "Searching the code, round 3 of at most 8. Claims checked: 1, passed: 1" in said
    assert "Needs without an accepted claim: none" in model.messages[2]


def test_an_agent_without_ideas_sees_code_that_it_has_not_seen(make_project) -> None:
    limits = {f"limits{n}__py": f"def limit_{n}(rate):\n    return rate + {n}\n" for n in range(9)}
    first, second = make_project(**limits), make_project("sara/shop", app__py=APP)
    model = Script(*(turn(finished=True) for _ in range(5)))
    assert investigate(JOB, [first, second], PERSON, model, judge) == []
    shown = [
        {n for n in range(9) if f"def limit_{n}(" in message.partition("Some code of")[2]}
        for message in model.messages
    ]
    assert [len(numbers) for numbers in shown] == [4, 4, 1, 0]
    assert set().union(*shown) == set(range(9))


def test_agent_may_stop_when_it_has_enough(make_project) -> None:
    code = "\n\n".join(f"def add_{n}(x):\n    return x + {n}" for n in range(20, 60))
    ideas = [idea(f"Adds {n} to a number.") for n in range(20, 26)]
    model = Script(turn(*ideas[:3]), turn(*ideas[3:]), turn(finished=True))
    claims = investigate(JOB, [make_project(app__py=code)], PERSON, model, judge)
    assert sum(claim.passed for claim in claims) == 6
    assert not model.answers


def test_agent_stops_when_searching_brings_nothing_new(make_project) -> None:
    code = "\n\n".join(f"def add_{n}(x):\n    return x + {n}" for n in range(20, 60))
    ideas = [idea(f"Adds {n} to a number.") for n in range(20, 26)]
    wrong = [turn(idea(f"Adds {n} to a number."), search=f"a{n}") for n in range(70, 79)]
    model = Script(turn(*ideas[:3]), turn(*ideas[3:]), *wrong)
    claims = investigate(JOB, [make_project(app__py=code)], PERSON, model, judge)
    assert sum(claim.passed for claim in claims) == 6
    assert len(claims) == 8  # Two more rounds without a good claim were enough.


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


@pytest.mark.parametrize(
    ("claim", "problem"),
    [
        (LIMIT, None),
        ("Stores counts in memory with FastAPI and a Redis counter.", None),
        ("Limit each user to 10 requests.", 'start with a verb that ends in "s"'),
        ("The app limits each user.", 'start with a verb that ends in "s"'),
        ("Calls limit_requests for each user.", "limit_requests is a name inside the code"),
        ("Raises TooManyRequests for each user.", "TooManyRequests is a name inside the code"),
        ("Limits users, suggesting a paid plan.", 'without "suggesting"'),
        ("Serves users with a FastAPI app.", None),
    ],
)
def test_claims_that_a_recruiter_cannot_read_are_returned(
    make_project, claim: str, problem: str | None
) -> None:
    code = f"{APP}\n\nclass TooManyRequests(Exception):\n    pass\n"
    model = Script(turn(), turn(idea(claim)), turn(), turn())
    claims = investigate(JOB, [make_project(app__py=code)], PERSON, model, judge)
    assert bool(claims) is (problem is None)
    if problem:
        news = model.messages[2].partition("Not used, because of a problem:")[2]
        assert f"{claim} -> " in news
        assert problem in news


def test_agent_hears_that_it_repeats_itself(make_project) -> None:
    again = "Limits every user to only 10 requests."
    model = Script(turn(), turn(idea(LIMIT)), turn(idea(again)), turn(), turn())
    claims = investigate(JOB, [make_project()], PERSON, model, judge)
    assert len(claims) == 1
    assert f"{again} -> already said" in model.messages[3]


def test_agent_sees_what_a_project_is_for(make_project) -> None:
    readme = (
        "# Demo\n\n[![Build](https://x.test/a.svg)](https://x.test)\n<img src='a.png'>\n"
        "**Shop** for [shoes](https://shoes.test). Key: sk-proj-abcdefghijklmnop1234567890\n"
        "```bash\nrun me\n```\nDone.\n"
    )
    project = make_project(app__py=APP, README__md=readme)
    assert describe(project).startswith("Demo Shop for shoes.")
    assert describe(project).endswith("Done.")
    assert "abcdefghijklmnop" not in describe(project)
    assert "run me" not in describe(project)

    skill = Skill(
        technology="FastAPI", project="sara/demo", commit="1", role=None, path="app.py", link=None
    )
    model = Script({"claims": []}, turn(), turn())
    investigate(JOB, [project], PERSON, model, judge, skills=[skill])
    assert "What the project says about itself:\nDemo Shop for shoes." in model.messages[0]
    assert "Found in its code: FastAPI\nWhat it says about itself: Demo Shop" in model.messages[1]
    assert describe(make_project("sara/empty")) == ""


@pytest.mark.parametrize(
    ("said", "meant"),
    [
        ("sara/demo", "sara/demo"),
        ("Demo", "sara/demo"),
        (" SARA/demo ", "sara/demo"),
        ("shop", ""),  # Two projects have this name.
        ("bilal/shop", "bilal/shop"),
        ("other", ""),
        ("", ""),
    ],
)
def test_project_that_a_model_means(said: str, meant: str) -> None:
    assert full_name(said, ["sara/demo", "sara/shop", "bilal/shop"]) == meant


def test_agent_hears_about_a_wrong_project_name(make_project) -> None:
    wrong = {"project": "nowhere", "words": "limit"}
    short = {"project": "demo", "words": "limit"}
    model = Script(
        {"claims": [], "searches": [wrong, short], "finished": False},
        turn(idea(LIMIT, "demo")),
        turn(),
    )
    (claim,) = investigate(JOB, [make_project()], PERSON, model, judge)
    assert claim.project == "sara/demo"
    assert "There is no project 'nowhere'." in model.messages[1]
    assert "Results in sara/demo for 'limit':" in model.messages[1]


@pytest.mark.parametrize(
    ("first", "again"),
    [
        (
            "Limits each user to 10 requests before an error.",
            "Counts requests and raises an error at 10 for the user.",
        ),
        (
            "Limits each user to 10 requests with a clear message.",
            "Protects the service from floods with a maximum of 10 requests.",
        ),
    ],
)
def test_a_repeated_claim_about_the_same_lines_is_dropped(
    make_project, first: str, again: str
) -> None:
    model = Script(turn(idea(first)), turn(idea(again)), turn(idea(again)), turn())
    claims = investigate(JOB, [make_project()], PERSON, model, judge)
    assert [claim.text for claim in claims] == [first]
    assert f"{again} -> already said" in model.messages[2]


def test_reasons_are_cut_before_the_check(make_project) -> None:
    model = Script(turn(idea("Limits each user to 10 requests to ensure stability.")), turn())
    (claim, *_) = investigate(JOB, [make_project()], PERSON, model, judge)
    assert claim.text == LIMIT
    assert claim.passed
