import pytest

from proofapply.words import alike, project_title, same_start


@pytest.mark.parametrize(
    ("one", "other", "same"),
    [
        ("Limits each user to 10 requests.", "Limits every user to 10 requests per minute.", True),
        ("Limits each user to 10 requests.", "Limits each user to 50 requests.", False),
        (
            "Builds a semantic index using LLM embeddings for knowledge base retrieval.",
            "Builds a semantic index using LLM embeddings to retrieve knowledge from documents.",
            True,
        ),
        ("Stores orders in Postgres.", "Sends orders to a printer.", False),
        ("", "Limits each user.", False),
    ],
)
def test_same_thing_in_other_words(one: str, other: str, same: bool) -> None:
    assert alike(one, other) is same
    assert alike(other, one) is same


@pytest.mark.parametrize(
    ("project", "title"),
    [
        ("sara/hr_resume_screening", "HR Resume Screening"),
        ("sara/multi-agent-chat", "Multi Agent Chat"),
        ("sara/UrbanFix_WebApp", "UrbanFix WebApp"),
        ("sara/chat-with-the-docs", "Chat with the Docs"),
        ("sara/PeerLess.AI", "PeerLess.AI"),
        ("sara/__", "sara/__"),
    ],
)
def test_project_names_read_well(project: str, title: str) -> None:
    assert project_title(project) == title


def test_sentences_that_start_alike() -> None:
    one = "Scores candidates against a job description and extracts data."
    assert same_start(one, "Scores a candidate against the job, with weights.")
    assert not same_start(one, "Scores candidates with a weighted rubric.")
    assert not same_start("Stores data.", "Stores data.")
