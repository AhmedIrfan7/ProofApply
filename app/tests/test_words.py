import pytest

from proofapply.words import alike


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
