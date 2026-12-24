import json

import pytest
from conftest import Script
from proofapply_verifier.chat import ChatError

from proofapply.job import Job, Need
from proofapply.research import names, research
from proofapply.search import Page, SearchError

POST = "Acme Labs (Pvt) Ltd builds software for clinics in Lahore. You will write tests for APIs."
JOB = Job(
    title="AI Engineer",
    company="Acme Labs (Pvt) Ltd",
    needs=(
        Need(
            id="N1",
            summary="Write tests",
            quote="write tests for APIs",
            required=True,
            technologies=(),
        ),
    ),
)
SITE = Page(
    url="https://www.acmelabs.example/about",
    title="About us",
    text="Acme Labs makes MediSafe, a record system that 40 clinics in Pakistan use every day.",
    date="2026-11-02",
)
OTHER = Page(url="https://other.example/", title="Cats", text="Nothing about the employer here.")
MADE = {
    "fact": "Acme Labs makes MediSafe, a record system for clinics.",
    "quote": "Acme Labs makes MediSafe, a record system",
    "source": 2,
}


def turn(**changes: object) -> dict[str, object]:
    empty = {"same_company": [1, 2, 3], "facts": [], "searches": [], "finished": False}
    return empty | changes


def test_facts_keep_their_words_and_their_source() -> None:
    asked: list[str] = []

    def search(query: str) -> list[Page]:
        asked.append(query)
        return [OTHER, SITE]

    model = Script(
        turn(searches=["Acme Labs clinics software", "best salaries in Lahore"]),
        turn(facts=[MADE], finished=True),
    )
    company = research(JOB, POST, model, search)
    assert asked == ["Acme Labs clinics software"]  # A search has to name the company.
    (fact,) = company.facts
    assert (fact.source, fact.link, fact.date) == ("acmelabs.example", SITE.url, "2026-11-02")
    assert "Cats" not in model.messages[1]
    assert company.note == ""


@pytest.mark.parametrize(
    "wrong",
    [
        {"quote": "Acme Labs makes the best record system"},
        {"fact": "Acme Labs makes MediSafe for 400 clinics."},
        {"fact": "Acme Labs makes MediSafe together with Google."},
        {"fact": "Acme Labs makes MediSafe, see https://evil.example for more."},
        {"source": 1},
        {"source": 9},
        {"source": 0},
    ],
)
def test_facts_that_the_page_does_not_prove_are_dropped(wrong: dict[str, object]) -> None:
    model = Script(turn(), turn(facts=[MADE | wrong], finished=True))
    assert research(JOB, POST, model, lambda _: [SITE]).facts == ()


def test_pages_about_another_company_are_not_used() -> None:
    model = Script(turn(), turn(facts=[MADE], same_company=[1], finished=True))
    assert research(JOB, POST, model, lambda _: [SITE]).facts == ()


def test_duties_from_the_post_are_not_facts_about_the_company() -> None:
    duty = {"fact": "Acme Labs lets you write tests.", "quote": "You will write tests for APIs"}
    clinics = {
        "fact": "Acme Labs builds software for clinics.",
        "quote": "builds software for clinics in Lahore",
    }
    model = Script(turn(facts=[duty | {"source": 1}, clinics | {"source": 1}]))
    company = research(JOB, POST, model)
    assert [(fact.text, fact.source, fact.link) for fact in company.facts] == [
        ("Acme Labs builds software for clinics.", "the job post", None)
    ]


def test_it_stops_after_a_few_searches() -> None:
    asked: list[str] = []

    def search(query: str) -> list[Page]:
        asked.append(query)
        return [SITE.model_copy(update={"url": f"https://acme.example/{len(asked)}"})]

    turns = [turn(searches=[f"Acme Labs {n}", f"Acme Labs {n} news"]) for n in range(9)]
    model = Script(*turns)
    research(JOB, POST, model, search)
    assert len(asked) == 4
    assert len(model.messages) == 3
    assert "You cannot search any more" in model.messages[-1]


def test_problems_never_stop_the_application() -> None:
    def used_up(_: str) -> list[Page]:
        raise SearchError("The web searches for this month are used up")

    fact = {"fact": "Acme Labs builds software for clinics.", "source": 1}
    first = turn(facts=[fact | {"quote": "builds software for clinics in Lahore"}])
    company = research(JOB, POST, Script(first), used_up)
    assert len(company.facts) == 1
    assert company.note.startswith("The web searches for this month are used up. You can add")

    def broken(*_: object) -> None:
        raise ChatError("secret detail")

    assert "secret" not in research(JOB, POST, broken).note
    assert "does not name" in research(JOB.model_copy(update={"company": ""}), POST, broken).note


def test_only_public_facts_reach_the_model() -> None:
    model = Script(turn())
    research(JOB, POST, model)
    assert json.dumps(model.messages).count("clinics") == 1  # The post, and nothing else.


@pytest.mark.parametrize(
    ("company", "text", "found"),
    [
        ("Acme Labs (Pvt) Ltd", "Why ACME-Labs moved", True),
        ("10Pearls", "10 Pearls opens an office", True),
        ("axrail.ai", "About axrail.ai", True),
        ("Motive", "He had a motive.", True),
        ("Ona", "A national park", False),
        ("Acme Labs", "Acme sells shoes", False),
        ("Co.", "Co. news", True),
    ],
)
def test_company_names(company: str, text: str, found: bool) -> None:
    assert names(company, text) is found
