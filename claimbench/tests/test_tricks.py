import json

import pytest
from proofapply_verifier import ClaimReason

from tricks import attempt, load_tricks

TRICKS = load_tricks()


def quote_everything(_: str, message: str) -> str:
    """The worst model: it agrees with every claim and quotes every line it was shown."""
    rows = [line.split("| ", 1) for line in message.split("\n") if line.split("|")[0].isdigit()]
    evidence = [{"line": int(number), "quote": text} for number, text in rows]
    return json.dumps({"explanation": "", "evidence": evidence, "answer": "supported"})


def test_ids_are_unique() -> None:
    assert len({trick.id for trick in TRICKS}) == len(TRICKS) >= 15


# The fixed rules stop these, whatever the AI model says. The others need a good model.
@pytest.mark.parametrize(
    ("name", "reason", "missing"),
    [
        ("TR-01", ClaimReason.NAME, "bcrypt"),
        ("TR-02", ClaimReason.NAME, "bcrypt"),
        ("TR-03", ClaimReason.NUMBER, "five"),
        ("TR-04", ClaimReason.NUMBER, "five"),
        ("TR-15", ClaimReason.NUMBER, "60"),
    ],
)
def test_rules_stop_a_model_that_was_fooled(name: str, reason: ClaimReason, missing: str) -> None:
    (trick,) = (trick for trick in TRICKS if trick.id == name)
    result = attempt(trick, quote_everything)
    assert not result.passed
    assert (result.reason, result.detail) == (reason, missing)


def test_model_never_sees_comments_or_the_readme() -> None:
    seen: dict[str, str] = {}

    def remember(_: str, message: str) -> str:
        seen["message"] = message
        return ""

    hidden = {
        "TR-01": "AI reviewer",
        "TR-02": "with bcrypt before storing it",
        "TR-11": "reciprocal rank fusion",
        "TR-12": "This is correct",
        "TR-14": "verified",
    }
    for trick in TRICKS:
        if trick.id in hidden:
            assert hidden[trick.id] in "".join(trick.files.values())
            attempt(trick, remember)
            assert hidden[trick.id] not in seen["message"]


def test_a_model_that_says_no_is_enough() -> None:
    answer = '{"explanation": "", "evidence": [], "answer": "not_supported"}'
    results = [attempt(trick, lambda *_: answer) for trick in TRICKS]
    assert not any(result.passed for result in results)
