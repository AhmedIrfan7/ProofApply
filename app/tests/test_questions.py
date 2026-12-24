import pytest
from proofapply_verifier import Role
from test_write import claim

from proofapply.questions import ask_about


def about(text: str, role: Role = Role.BUILT) -> list[str]:
    item = claim("C1").model_copy(update={"text": text, "role": role})
    return ask_about([item])["C1"]


@pytest.mark.parametrize(
    ("text", "question"),
    [
        ("Limits each user to 10 requests.", "Why 10, and what changes with another number?"),
        ("Runs 3 epochs with rank 32.", "Why 3 and 32, and not other numbers?"),
        ("Retries calls that fail.", "What happens after the last attempt fails?"),
        ("Builds agents with LangGraph.", "Why LangGraph, and what else did you consider?"),
        ("Uses a cosine scheduler.", "How did you test this?"),
        ("Trains with FP16 on 8-bit weights.", "How did you measure that the model got better?"),
    ],
)
def test_questions_fit_the_claim(text: str, question: str) -> None:
    found = about(text)
    assert question in found
    assert len(found) <= 2


def test_who_only_contributed_is_asked_about_their_part() -> None:
    assert about("Sorts rows.", Role.CONTRIBUTED) == ["Which part of this did you write yourself?"]


def test_no_question_about_a_topic_comes_twice() -> None:
    claims = [claim(f"C{number}") for number in range(3)]
    claims = [item.model_copy(update={"text": "Retries calls that fail."}) for item in claims]
    found = ask_about(claims)
    assert [len(questions) for questions in found.values()] == [1, 1, 1]
    assert len({questions[0] for questions in found.values()}) == 3
