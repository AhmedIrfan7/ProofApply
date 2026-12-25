from claims import load
from counted import HERE, load_counted

CLAIMS = load_counted()


def test_claims_are_complete() -> None:
    projects = {project.id for project in load(HERE / "data" / "development.json").projects}
    assert len({claim.id for claim in CLAIMS}) == len(CLAIMS) >= 35
    assert {claim.project for claim in CLAIMS} <= projects
    assert 10 < sum(claim.true for claim in CLAIMS) < len(CLAIMS) - 10


def test_every_claim_names_a_number() -> None:
    words = ("three", "five", "six", "eight")
    for claim in CLAIMS:
        text = claim.claim.lower()
        assert any(sign.isdigit() for sign in text) or any(word in text.split() for word in words)
